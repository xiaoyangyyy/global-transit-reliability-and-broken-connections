"""Offline regression tests for the CLI, using synthetic GTFS and protobuf data."""

import contextlib
import io
import json
import os
import sqlite3
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import collect
from collect import core


class Response(contextlib.nullcontext):
    def __init__(self, data, status=200):
        super().__init__(self)
        self.status_code = status
        self.headers = {"ETag": '"sample"'}
        self.data = data

    def iter_content(self, chunk_size):
        yield self.data


def protobuf():
    msg = core.pb.FeedMessage()
    msg.header.gtfs_realtime_version = "2.0"
    vehicle = msg.entity.add(id="bus-1").vehicle
    vehicle.position.latitude = 42.3
    vehicle.position.longitude = -71.1
    return msg.SerializeToString()


def schedule():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name in ("stops", "routes", "trips", "stop_times"):
            z.writestr(name + ".txt", "example\n")
    return buf.getvalue()


class CollectorTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())) / "archive"
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.out = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(self.out))
        self.http = self.enterContext(
            patch.object(
                core, "response", side_effect=AssertionError("Unexpected request")
            )
        )

    def cli(self, *args):
        return collect.main(["--output", str(self.root), "--reserve-gb", "0", *args])

    def test_public_catalog(self):
        items = list(collect.catalog())
        self.assertEqual(len({i["id"] for i in items}), 775)
        cfg, skipped = collect.configure(items)
        self.assertEqual(
            [len(cfg["static"]), len(cfg["realtime"]), len(skipped)], [395, 241, 139]
        )
        self.assertEqual(self.cli("--city", "波士顿", "--list"), 0)
        for key in ["mdb-437", "mdb-1602", "mdb-1603", "mdb-1604"]:
            self.assertIn(key, self.out.getvalue())
        self.assertFalse(self.root.exists())

    def test_unavailable_credentials_are_not_requested(self):
        self.assertEqual(self.cli("--feed", "tdg-42436"), 2)
        self.assertEqual(self.cli("--feed", "mdb-3387"), 2)
        self.assertFalse(self.root.exists())
        os.environ["TRANSIT_TOKEN_TDG_42436"] = "FAKE/LOCAL+TOKEN"
        self.http.side_effect = [Response(protobuf())]
        self.assertEqual(self.cli("--feed", "tdg-42436"), 0)
        self.assertIn("FAKE%2FLOCAL%2BTOKEN", self.http.call_args.args[0])
        self.assertNotIn("FAKE", self.out.getvalue())
        self.assertNotIn("FAKE", (self.root / "state.json").read_text())

    def test_timetable(self):
        payload = schedule()
        self.http.side_effect = [Response(payload)]
        self.assertEqual(self.cli("--once", "--feed", "mdb-437"), 0)
        path = self.root / "schedules" / ("mdb-437_" + core.digest(payload) + ".zip")
        self.assertEqual(path.read_bytes(), payload)
        record = json.loads((self.root / "schedule_history.jsonl").read_text())
        self.assertEqual(record["file"], path.name)

    def test_restart_conditional_dedup(self):
        msg = protobuf()
        self.http.side_effect = [Response(msg), Response(msg), Response(b"", 304)]
        for offset in (0, 1, 100, 200):
            with patch.object(collect.time, "time", return_value=1800000000 + offset):
                self.assertEqual(self.cli("--feed", "mdb-1602"), 0)
        self.assertEqual(self.http.call_count, 3)
        self.assertEqual(self.http.call_args.args[1]["If-None-Match"], '"sample"')
        db = next((self.root / "realtime").glob("*.sqlite3"))
        with contextlib.closing(sqlite3.connect(db)) as con:
            events = con.execute(
                "SELECT result,positions FROM observations ORDER BY id"
            ).fetchall()
            self.assertEqual(events, [("saved", 1), ("unchanged", 1), ("unchanged", 1)])
            blobs = con.execute("SELECT protobuf_zstd FROM blobs").fetchall()
            self.assertEqual(len(blobs), 1)
            self.assertEqual(core.zs.ZstdDecompressor().decompress(blobs[0][0]), msg)

    def test_host_backoff(self):
        self.http.side_effect = core.HTTPFail("http_429", 3600)
        self.assertEqual(self.cli("--feed", "mdb-1602", "--feed", "mdb-1603"), 1)
        self.assertEqual(self.http.call_count, 1)
        state = json.loads((self.root / "state.json").read_text())
        self.assertGreaterEqual(
            state["_hosts"]["cdn.mbta.com"], state["mdb-1602"]["received"] + 3600
        )

    def test_foreign_folder_and_disk_reserve(self):
        self.root.mkdir()
        (self.root / "other.txt").write_text("keep")
        self.assertEqual(self.cli("--feed", "mdb-1602"), 1)
        self.assertEqual(list(self.root.iterdir()), [self.root / "other.txt"])
        self.root = self.root.parent / "separate"
        self.assertEqual(self.cli("--feed", "mdb-1602", "--reserve-gb", "9999999"), 1)
        self.http.assert_not_called()

    def test_loop_pause(self):
        self.http.side_effect = [Response(protobuf())]
        with patch.object(
            collect.time,
            "sleep",
            side_effect=lambda _: (self.root / "PAUSE.txt").touch(),
        ):
            self.assertEqual(self.cli("--feed", "mdb-1602", "--loop"), 130)
        self.assertEqual(self.cli("--feed", "mdb-1602"), 130)
        self.assertEqual(self.http.call_count, 1)


if __name__ == "__main__":
    unittest.main()
