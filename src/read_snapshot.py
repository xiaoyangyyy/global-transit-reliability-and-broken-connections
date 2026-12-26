"""Inspect GTFS Realtime archive ZIPs without extracting the entire archive."""
import argparse
import csv
import hashlib
import io
from pathlib import Path
from zipfile import ZipFile


def snapshots(folder, day, feed):
    prefix = f"RT-{day}-"
    with ZipFile(folder / f"{prefix}000.zip") as z:
        with z.open("observations.csv") as f:
            rows = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", newline=""))
            yield from (row for row in rows if row["feed"] == feed and row["result"] == "saved")


def extract(folder, day, key):
    import zstandard

    name = f"blobs/{key}.pb.zst"
    for archive in sorted(folder.glob(f"RT-{day}-[0-9][0-9][0-9].zip")):
        if archive.name.endswith(("-000.zip", "-900.zip")):
            continue
        with ZipFile(archive) as z:
            if name not in z.NameToInfo:
                continue
            data = zstandard.ZstdDecompressor().decompress(z.read(name), max_output_size=100*1024**2)
            if hashlib.sha256(data).hexdigest() != key:
                raise ValueError(f"SHA-256 mismatch in {archive}")
            return data
    raise FileNotFoundError(f"No local payload for {key}. Check the index and downloaded parts.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("day", help="UTC date, for example 20261222")
    parser.add_argument("feed", help="GTFS Realtime source ID")
    parser.add_argument("--save-first", type=Path, help="Save the earliest changed message as protobuf")
    args = parser.parse_args()
    rows = sorted(snapshots(args.folder, args.day, args.feed), key=lambda r: int(r["received_utc"]))
    print(f"{len(rows)} saved records")
    if rows:
        print("First record", rows[0])
    if args.save_first:
        if not rows:
            parser.error("No saved messages for this source on this date")
        data = extract(args.folder, args.day, rows[0]["sha256"])
        with args.save_first.open("xb") as f:
            f.write(data)
