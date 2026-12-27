"""Fetch or verify the independent non-control signing clips, without running the detector."""
from __future__ import annotations

import argparse
import csv
import hashlib
import lzma
import re
import shutil
import subprocess
import zlib
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.request import Request, urlopen

# The first 60 streams of the Mexican archive make up its entire frontal test
# partition. The downloaded prefix covers those entries in a single LZMA2 block.
# The SHA-256 values are for the bytes requested, not a partial archive treated as whole.
SOURCES = {
    "lesco": ("LESCO.rar", "https://zenodo.org/api/records/5756387/files/LESCO-video-dataset.rar/content",
              210101002, "2d2a7657fecc0c8fa7292cc400411fa52fc0d0b3d961472a17a009efe12aff86"),
    "lsm": ("Mexican.7z.part", "https://zenodo.org/records/14689869/files/MSL-dynamic-signs-frontal-view.7z?download=1",
            278003744, "83bd55986c5cb09fd178e9eb28a7924f71db413b95fea3c51ce7d0dd9080b33d"),
    "arabic": ("arabic.rar", "https://zenodo.org/records/8035320/files/Dataset.rar?download=1",
               23007698, "20469b68507d916a1e25c0d20ee68dd1a7ffdb60c354bce2e958f60691bc2ee8"),
}


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def archive(dataset: str, cache: Path) -> Path:
    name, url, length, checksum = SOURCES[dataset]
    target = cache / name
    if target.is_symlink():
        raise ValueError(f"Unexpected link in cache {target}")
    if target.exists():
        if digest(target) != checksum:
            raise ValueError(f"Invalid cached download {target}")
        return target
    headers = {"User-Agent": "HandsFree-Video-Tests/1", "Accept-Encoding": "identity"}
    if dataset == "lsm":
        headers["Range"] = f"bytes=0-{length-1}"
    missing = length
    with NamedTemporaryFile(dir=cache, delete=False) as tmp:
        temp_path = Path(tmp.name)
    try:
        with urlopen(Request(url, headers=headers), timeout=120) as response, temp_path.open("wb") as out:
            if response.geturl().split(":", 1)[0] != "https":
                raise ValueError("Expected an HTTPS download")
            if response.status == 206 and not response.headers.get("Content-Range", "").startswith("bytes 0-"):
                raise ValueError("The server did not return the start of the archive")
            while missing:
                chunk = response.read(min(missing, 1 << 20))
                if not chunk:
                    raise ValueError(f"Short response for {name}")
                out.write(chunk)
                missing -= len(chunk)
        if digest(temp_path) != checksum:
            raise ValueError(f"Download checksum mismatch for {name}")
        temp_path.replace(target)
    finally:
        temp_path.unlink(missing_ok=True)
    return target


def mexican_clips(path: Path, rows: list[dict[str, str]]):
    """Decode the original 7-Zip LZMA2 stream up to each indexed MP4, without transcoding."""
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_RAW,
                                    filters=[{"id": lzma.FILTER_LZMA2, "dict_size": 1 << 23}])
    with path.open("rb") as stream:
        stream.seek(32)
        offset = 0

        def consume(n: int) -> bytearray:
            result = bytearray()
            while len(result) < n:
                data = stream.read(1 << 17) if decoder.needs_input else b""
                if decoder.needs_input and not data:
                    raise ValueError("LZMA2 stream ended before the last selected member")
                result.extend(decoder.decompress(data, max_length=n - len(result)))
            return result

        for row in sorted(rows, key=lambda r: int(r["stream_offset"])):
            start = int(row["stream_offset"])
            if start < offset or start > 1_168_703_673:
                raise ValueError("Invalid uncompressed member offset")
            consume(start - offset)
            data = consume(int(row["source_bytes"]))
            if f"{zlib.crc32(data):08x}" != row["crc32"]:
                raise ValueError(f"Archive member CRC mismatch for {row['member']}")
            offset = start + len(data)
            yield row, data


def rar_clips(path: Path, rows: list[dict[str, str]]):
    tar = shutil.which("bsdtar")
    if not tar:
        raise RuntimeError("Install bsdtar (libarchive with RAR5 support)")
    for row in rows:
        yield row, subprocess.check_output([tar, "-xOf", str(path), "--", row["member"]])


def run(out: Path, manifest: Path, cache: Path | None) -> None:
    with manifest.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source, delimiter="\t"))
    if not rows or len({row["file"] for row in rows}) != len(rows):
        raise ValueError("Empty manifest or repeated filename")
    for row in rows:
        if row["dataset"] not in SOURCES or not re.fullmatch(r"[a-z0-9-]+\.mp4", row["file"]):
            raise ValueError("Unexpected dataset or filename")
        path = out / row["file"]
        if path.is_symlink() or (path.exists() and digest(path) != row["sha256"]):
            raise ValueError(f"Refusing to overwrite {path}")
    if cache is not None:
        out.mkdir(parents=True, exist_ok=True)
        cache.mkdir(parents=True, exist_ok=True)
        for dataset in SOURCES:
            missing = [r for r in rows if r["dataset"] == dataset and not (out / r["file"]).exists()]
            if not missing:
                continue
            print(f"Preparing {len(missing)} clips from {dataset}", flush=True)
            src = archive(dataset, cache)
            extract = mexican_clips if dataset == "lsm" else rar_clips
            for row, data in extract(src, missing):
                if hashlib.sha256(data).hexdigest() != row["sha256"]:
                    raise ValueError(f"Video checksum mismatch for {row['member']}")
                with (out / row["file"]).open("xb") as clip:
                    clip.write(data)
    for row in rows:
        path = out / row["file"]
        if not path.is_file() or digest(path) != row["sha256"]:
            raise ValueError(f"Missing or damaged video {path}")
    extras = {p.name for p in out.glob("*.mp4")} - {row["file"] for row in rows}
    if extras:
        raise ValueError(f"{len(extras)} unrelated MP4 files in {out}. Use a dedicated directory.")
    frames = sum(int(row["frames"]) for row in rows)
    seconds = sum(float(row["duration_s"]) for row in rows)
    print(f"Verified {len(rows)} unique files, {frames} video frames, {seconds:.3f} seconds.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="Dedicated directory for the original MP4 files")
    parser.add_argument("--manifest", type=Path, default=Path(__file__).resolve().parents[1] / "docs/video/signs/manifest.tsv")
    parser.add_argument("--verify", action="store_true", help="Validate the existing set offline")
    parser.add_argument("--cache", type=Path, help="Keep the two RARs and the 7z prefix for future runs")
    args = parser.parse_args()
    if args.verify or args.cache:
        run(args.out, args.manifest, None if args.verify else args.cache)
    else:
        with TemporaryDirectory(prefix="handsfree-signs-") as scratch:
            run(args.out, args.manifest, Path(scratch))


if __name__ == "__main__":
    main()
