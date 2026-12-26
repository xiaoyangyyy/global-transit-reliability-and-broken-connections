"""Collect selected public GTFS and GTFS Realtime feeds. Python 3.11+."""

import argparse
import csv
import io
import json
import math
import os
import re
import sys
import time
import zipfile
from pathlib import Path
from urllib.parse import quote, urlsplit

from archive import continuous as core

ROOT = Path(__file__).resolve().parents[1]
MARK = "transit-collector-v1\n"
BUSONE = "proxy.busone.app"


def read_table(archive, name):
    with archive.open(name + ".csv") as raw:
        return list(
            csv.reader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
        )[1:]


def catalog():
    """Combine the public survey URLs with the actual study's source IDs."""
    with zipfile.ZipFile(ROOT / "survey/Transit_metadata_CSV.zip") as archive:
        static = read_table(archive, "班表目录")
        live = {r[1]: r for r in read_table(archive, "实时接口")}
    for row in static:
        yield {
            "id": row[0],
            "kind": "GTFS",
            "publisher": row[1],
            "url": row[14],
            "schedules": [row[0]],
            "seconds": 86400,
            "source": row[13],
        }
    with (ROOT / "data/archive/realtime.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        for feed in csv.DictReader(f):
            row = live[feed["feed"]]
            size = int(row[10]) if row[10].isdigit() else 0
            interval = 300 if feed["kind"] == "SA" else (120 if size > 400000 else 90)
            if size > 1500000:
                interval = 900 if size > 5000000 else 240
            if row[8] in {"403", "404", "410"}:
                interval = max(interval, 300)
            yield {
                "id": feed["feed"],
                "kind": feed["kind"],
                "publisher": feed["publisher"],
                "url": row[16],
                "schedules": feed["schedules"].split(),
                "seconds": interval,
                "source": feed["source"],
            }


def select(args):
    feeds = list(catalog())
    if args.feed:
        ids = set(args.feed)
        missing = ids.difference(f["id"] for f in feeds)
        if missing:
            raise ValueError("Unknown feed: " + ", ".join(sorted(missing)))
        return [f for f in feeds if f["id"] in ids]
    if args.city:
        with (ROOT / "data/city_coverage.csv").open(
            encoding="utf-8-sig", newline=""
        ) as fp:
            matches = {
                row["schedule_id"]
                for row in csv.DictReader(fp)
                if args.city.strip().casefold()
                in (row["city"].casefold(), row["city_zh"].casefold())
            }
        if len(matches) != 1:
            raise ValueError(
                "City must match one network. Use --network with a schedule ID: "
                + (", ".join(sorted(matches)) or "see data/city_coverage.csv")
            )
        args.network = matches.pop()
    if args.network:
        feeds = [f for f in feeds if args.network in f["schedules"]]
        if not feeds:
            raise ValueError("Unknown network: " + args.network)
    return feeds


def configure(feeds):
    """Never write resolved URLs or personal contact information to the archive."""
    cfg = {
        "static": [],
        "realtime": [],
        "mode": os.getenv("BUSONE_USE", ""),
        "contact": os.getenv("BUSONE_CONTACT", "").strip(),
    }
    if cfg["mode"] not in ("", "personal", "nonprofit", "commercial"):
        raise ValueError("Unknown BUSONE_USE")
    if cfg["contact"] and (
        not cfg["contact"].isascii() or not cfg["contact"].isprintable()
    ):
        raise ValueError("BUSONE_CONTACT must be printable ASCII")
    skipped = {}
    for item in feeds:
        item = item.copy()
        key = item["id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", key):
            raise ValueError("Invalid feed ID")
        u = urlsplit(item["url"])
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username
            or u.password
            or u.port not in (None, 443)
        ):
            raise ValueError("Expected a public HTTPS endpoint for " + key)
        if "[见来源页]" in item["url"]:
            var = "TRANSIT_TOKEN_" + re.sub("[^A-Z0-9]", "_", key.upper())
            token = os.environ.get(var)
            if not token:
                skipped[key] = var
                continue
            item["url"] = item["url"].replace("[见来源页]", quote(token, safe=""))
        if u.hostname == BUSONE and not (cfg["contact"] and cfg["mode"]):
            skipped[key] = "BUSONE_CONTACT + BUSONE_USE"
            continue
        cfg["static" if item["kind"] == "GTFS" else "realtime"].append(item)
    return cfg, skipped


def storage(path, reserve):
    path = path.absolute()
    path.mkdir(parents=True, exist_ok=True)
    core.check_folder(path)
    marker = path / "ARCHIVE_ID.txt"
    core.plain(marker)
    if not marker.exists():
        if any(path.iterdir()):
            raise ValueError(
                "Choose an empty output folder or a previously created CLI archive"
            )
        with marker.open("x", encoding="ascii", newline="") as f:
            f.write(MARK)
    if marker.read_bytes() != MARK.encode():
        raise ValueError(
            "Unrecognized archive marker. Choose a separate output folder."
        )
    return core.Disk(
        {
            "volume": str(path),
            "serial": path.stat().st_dev,
            "folder": ".",
            "mark": MARK,
            "reserve": int(reserve * 1e9),
        }
    )


def collect(disk, cfg, loop):
    """One request at a time. Honor per-feed and per-host cooldowns across restarts."""
    started = core.utc()
    items = cfg["realtime"] + cfg["static"]
    by_id = {f["id"]: f for f in items}
    host = {k: urlsplit(f["url"]).hostname for k, f in by_id.items()}
    state_file = disk.root / "state.json"
    core.plain(state_file)
    states = (
        json.loads(state_file.read_text(encoding="utf-8"))
        if state_file.exists()
        else {}
    )
    pending = set(by_id)
    errors = 0
    while pending:
        disk.verify()
        now = time.time()

        def due(k):
            return max(
                states.get(k, {}).get("next", 0),
                states.get("_hosts", {}).get(host[k], 0),
            )

        key = min(pending, key=lambda k: (due(k), states.get(k, {}).get("next", 0), k))
        if due(key) > now:
            if not loop and (
                states.get(key, {}).get("next", 0) > now or due(key) - now > 3
            ):
                print(key, "cooldown until", core.utc(due(key)), flush=True)
                pending.remove(key)
                continue
            time.sleep(min(2, due(key) - now))
            continue

        item = by_id[key]
        static = item["kind"] == "GTFS"
        disk.verify(1500000000 if static else 160000000)
        prev = states.get(key, {})
        result = core.get(disk, item, prev, cfg)
        free = disk.verify()
        code = result["result"]
        if static:
            stored = result.get("raw_bytes", 0)
            if code == "saved":
                path = disk.root / "schedule_history.jsonl"
                core.plain(path)
                with path.open("a", encoding="utf-8") as fp:
                    fp.write(json.dumps(dict(id=key, **result)) + "\n")
        else:
            archive = core.Archive(disk)
            try:
                stored = archive.put(key, result, prev)
                archive.flush()
            finally:
                archive.close()
        states[key] = core.update(prev, result, item, stored)
        delay = 2
        if code in ("http_429", "http_503"):
            delay = max(1800 if code == "http_429" else 60, result.get("retry", 0))
        elif code in ("http_401", "http_403"):
            delay = 60
        states.setdefault("_hosts", {})[host[key]] = time.time() + delay
        core.dump(state_file, states)
        core.status(disk, items, states, started, free, "loop" if loop else "once")
        print(core.utc(), key, code, flush=True)
        if code not in ("saved", "unchanged"):
            errors += 1
        if not loop:
            pending.remove(key)
    return int(errors > 0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    pick = parser.add_mutually_exclusive_group(required=True)
    pick.add_argument(
        "--feed", action="append", help="Exact feed ID. Repeat for multiple feeds."
    )
    pick.add_argument("--city", help="City name from data/city_coverage.csv")
    pick.add_argument(
        "--network", help="Static schedule ID and associated realtime feeds"
    )
    pick.add_argument(
        "--all", action="store_true", help="Select every configured source"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--list", action="store_true", help="List sources without downloads"
    )
    mode.add_argument(
        "--once", action="store_true", help="One pass over due feeds (default)"
    )
    mode.add_argument(
        "--loop", action="store_true", help="Poll until Ctrl+C or PAUSE.txt"
    )
    parser.add_argument("--output", type=Path, default=Path("transit-data"))
    parser.add_argument(
        "--reserve-gb", type=float, default=1.0, help="Free space to retain in GB"
    )
    args = parser.parse_args(argv)
    if not math.isfinite(args.reserve_gb) or args.reserve_gb < 0:
        parser.error("--reserve-gb must be finite and nonnegative")
    if (
        args.city is not None
        and not args.city.strip()
        or args.network is not None
        and not args.network.strip()
    ):
        parser.error("Empty selection")
    try:
        feeds = select(args)
        cfg, skipped = configure(feeds)
        if args.list:
            for f in feeds:
                print(
                    f["id"],
                    f["kind"],
                    f["publisher"],
                    f["seconds"],
                    skipped.get(f["id"], "ready"),
                    f["source"],
                    sep="\t",
                )
            return 0
        for key, name in skipped.items():
            print(f"{key}: skipped, missing {name}", file=sys.stderr)
        if len(feeds) == len(skipped):
            return 2
        disk = storage(args.output, args.reserve_gb)
        with core.lock(disk):
            return collect(disk, cfg, args.loop)
    except (InterruptedError, KeyboardInterrupt):
        print("Collection paused.")
        return 130
    except (ValueError, OSError) as exc:
        print("Collection stopped:", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
