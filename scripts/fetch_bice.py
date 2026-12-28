"""Retrieve the unmodified BiCE-HG v2 subset described in manifest.tsv.

Run with Python 3.10+ and curl. Re-running verifies and skips existing clips.
The only remote source is the public University of Sheffield Figshare archive.
"""
import argparse
import csv
import hashlib
import struct
import subprocess
import time
import zlib
from pathlib import Path

MANIFEST = Path(__file__).resolve().parents[1] / "docs/video/bice/manifest.tsv"
URL = "https://ndownloader.figshare.com/files/64900986"
ARCHIVE_SIZE = 19_798_018_558


def fetch(row):
    # Read just one raw MP4's local ZIP header and deflated payload.
    offset, size = int(row["zip_offset"]), int(row["compressed_bytes"])
    limit = size + 512
    if not (0 < size < 20_000_000 and 0 <= offset <= ARCHIVE_SIZE - limit):
        raise ValueError("Unexpected byte range")
    raw = subprocess.check_output([
        "curl", "-q", "--fail", "--silent", "--show-error", "--location",
        "--proto", "=https", "--proto-redir", "=https", "--max-time", "90",
        "--max-filesize", str(limit), "--range", f"{offset}-{offset+limit-1}", URL,
    ])
    if len(raw) != limit or raw[:4] != b"PK\x03\x04":
        raise ValueError("Expected a byte range from the BiCE-HG v2 ZIP archive")
    name_len, extra_len = struct.unpack_from("<HH", raw, 26)
    if raw[30:30+name_len].decode() != row["archive_member"]:
        raise ValueError("Unexpected ZIP member")
    start = 30 + name_len + extra_len
    decoder = zlib.decompressobj(-15)
    data = decoder.decompress(raw[start:start + size], 24_000_000)
    if not decoder.eof or decoder.unused_data:
        raise ValueError("Unexpected compressed member size")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--verify", action="store_true", help="verify existing files without network access")
    args = parser.parse_args()
    media = args.out
    if not args.verify:
        media.mkdir(exist_ok=True, parents=True)
    with MANIFEST.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            name = row["file"]
            if Path(name).name != name or not name.endswith(".mp4"):
                raise ValueError("Invalid file name")
            path = media / name
            exists = path.exists()
            if path.is_symlink() or (args.verify and not exists):
                raise ValueError(f"Missing or invalid video {path}")
            data = path.read_bytes() if exists else fetch(row)
            if hashlib.sha256(data).hexdigest() != row["sha256"]:
                raise ValueError(f"Checksum mismatch for {name}")
            if not exists:
                with path.open("xb") as fp:
                    fp.write(data)
                time.sleep(1)
            print(f"Verified {name}")


if __name__ == "__main__":
    main()
