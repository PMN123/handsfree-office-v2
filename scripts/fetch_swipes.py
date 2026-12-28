"""Prepare selected CC BY 4.0 gestures from Zenodo. No network requests with --verify.

See docs/VIDEO_TESTS.md for attribution and sampling. Only the selected ZIP
members are requested. Run one instance per output directory and keep the
recordings out of source control. Requires curl, ffmpeg with libx264 and ffprobe.
"""
import argparse
import csv
import io
import json
import os
import subprocess
import zipfile
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

MANIFEST = Path(__file__).resolve().parents[1] / "docs/video/swipes.tsv"
ARCHIVE = "https://zenodo.org/records/16040322/files/hand_gesture_dataset_videos.zip"
SIZE = 22_909_383_561
TAIL = 524_288
TAIL_SHA = "a830768a20aa11cccb907e904c7a6b1d580fa4fdb37df6be3534e92d147e8599"


def download(offset, length):
    """Fetch a single bounded range. Stop immediately on rate or size errors."""
    if not (0 <= offset < SIZE and 0 < length <= 36_000_000 and offset + length <= SIZE):
        raise ValueError("Invalid archive range")
    command = [
        "curl", "-qfsSL", "--proto", "=https", "--proto-redir", "=https",
        "--connect-timeout", "30", "--max-time", "220", "--max-filesize", str(length),
        "--range", f"{offset}-{offset + length - 1}", "--write-out", "%{stderr}%{http_code}", ARCHIVE,
    ]
    data = subprocess.run(command, check=True, capture_output=True)
    if data.stderr.strip() != b"206" or len(data.stdout) != length:
        raise ValueError("The source did not return the requested byte range")
    return data.stdout


class Ranges(io.RawIOBase):
    """Expose just the ZIP64 directory and one compressed member to zipfile."""

    def __init__(self):
        self.pos = self.offset = 0
        self.block = b""
        self.tail = download(SIZE - TAIL, TAIL)
        if sha256(self.tail).hexdigest() != TAIL_SHA:
            raise ValueError("The publisher's archive directory changed")

    def seekable(self):
        return True

    def seek(self, offset, whence=os.SEEK_SET):
        self.pos = (0, self.pos, SIZE)[whence] + offset
        return self.pos

    def tell(self):
        return self.pos

    def read(self, count=-1):
        start = self.pos
        self.pos = min(SIZE, start + count) if count >= 0 else SIZE
        base = SIZE - TAIL
        if start >= base:
            return self.tail[start - base:self.pos - base]
        if self.offset <= start and self.pos <= self.offset + len(self.block):
            return self.block[start - self.offset:self.pos - self.offset]
        raise ValueError("Read outside the selected ZIP member")

    def source(self, row):
        with zipfile.ZipFile(self) as archive:
            info = archive.getinfo(row["member"])
            if not 0 < info.file_size <= 35_000_000:
                raise ValueError("Unexpected original clip size")
            self.offset = info.header_offset
            self.block = download(self.offset, info.compress_size + 256)
            raw = archive.read(info)
        if sha256(raw).hexdigest() != row["source_sha256"]:
            raise ValueError("Original clip failed the SHA-256 check")
        return raw


def selected(sample, split):
    manifest = MANIFEST.with_name("postures.tsv") if sample == "postures" else MANIFEST
    with manifest.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            person, take, gesture = (int(row[key]) for key in ("participant", "take", "class_id"))
            if row["file"] != f"c{gesture:02}-u{person:02}-t{take}.mp4":
                raise ValueError("Unexpected recording name")
            if split != "all" and split != row["split"]:
                continue
            initial = take == (person + 1) % 3 + 1
            if sample == "demo" and (person != 1 or not initial):
                continue
            if (sample == "first" and not initial) or (sample == "extra" and initial):
                continue
            yield row


def check_video(path):
    result = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_packets",
        "-show_entries", "stream=width,height,nb_frames,codec_name:packet=pts_time",
        "-of", "json", str(path),
    ])
    data = json.loads(result)
    times = sorted(float(p["pts_time"]) for p in data["packets"])
    fmt = {"width": 1280, "height": 720, "nb_frames": "120", "codec_name": "h264"}
    streams = data["streams"]
    if (len(streams) != 1 or not fmt.items() <= streams[0].items()
            or len(times) != 120 or any(abs(t - i / 30) > .00001 for i, t in enumerate(times))):
        raise ValueError(f"Unexpected video tracks or timestamps for {path.name}")


def transcode(raw, target):
    with TemporaryDirectory(dir=target.parent) as folder:
        tmp = Path(folder) / "clip.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-n", "-threads", "1",
            "-f", "avi", "-i", "pipe:0", "-map", "0:v:0", "-an", "-map_metadata", "-1",
            "-vf", "scale=1280:720:flags=lanczos", "-fps_mode", "passthrough",
            # Multiple x264 workers with rate control can change decoded pixels
            # between two runs even with the same AVI bytes and encoder version.
            "-c:v", "libx264", "-threads", "1", "-preset", "veryfast", "-crf", "16",
            "-maxrate", "7M", "-bufsize", "7M", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(tmp),
        ], check=True, input=raw)
        check_video(tmp)
        tmp.replace(target)


def saved_digests(index, rows):
    """Trust a local encoder hash only when the receipt matches the pinned source."""
    if not index.is_file():
        return {}
    with index.open(encoding="utf-8", newline="") as file:
        local = {row["file"]: row for row in csv.DictReader(file, delimiter="\t")}
    return {r["file"]: local[r["file"]]["sha256"] for r in rows
            if r["file"] in local and r["source_sha256"] == local[r["file"]].get("source_sha256")}


def prepare(out, rows, verify):
    archive = None
    local = []
    # Keep per-clip receipts until the entire batch has a final index. An
    # interrupted download can then resume without assuming that a local
    # encode will reproduce the reference file's hash across machines.
    pending = out / ".receipts"
    if not verify:
        if pending.is_symlink():
            raise ValueError("Unexpected symlink for video receipts")
        pending.mkdir(exist_ok=True)
    known = saved_digests(out / "INDEX.tsv", rows) if verify else {}
    for row in rows:
        path = out / row["file"]
        receipt = pending / (path.name + ".tsv")
        if not verify:
            known.update(saved_digests(receipt, [row]))
        if path.exists():
            if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 12_000_000:
                raise ValueError(f"Unexpected existing file {path}")
            check_video(path)
            if sha256(path.read_bytes()).hexdigest() != known.get(path.name, row["sha256"]):
                raise ValueError(f"Unexpected video hash for {path}. Choose an empty folder.")
        elif verify:
            raise FileNotFoundError(path)
        else:
            if archive is None:
                archive = Ranges()
            transcode(archive.source(row), path)
        digest = sha256(path.read_bytes()).hexdigest()
        local.append(dict(row, sha256=digest))
        if not verify and path.name not in known:
            with TemporaryDirectory(dir=pending) as folder:
                tmp = Path(folder) / "clip.tsv"
                write_index(tmp, local[-1:])
                tmp.replace(receipt)
        print(path.name, "verified" if digest == row["sha256"] else "local encoder hash",
              flush=True)
    return local


def write_index(index, rows):
    with index.open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--sample", choices=("demo", "first", "extra", "all", "postures"), default="demo",
                        help="four demo clips by default. All swipes transfer about 3.4 GB. Postures are separate")
    parser.add_argument("--split", choices=("dev", "holdout", "all"), default="all")
    parser.add_argument("--verify", action="store_true", help="check the local receipt or reference hashes offline")
    args = parser.parse_args()
    out = args.out.expanduser().resolve()
    if args.sample == "postures" and args.split != "all":
        parser.error("Use the full postures sample without a swipe split")
    rows = list(selected(args.sample, args.split))
    if not rows:
        parser.error("No matching clips. The demo is in the dev split.")
    index = out / "INDEX.tsv"
    try:
        if not args.verify:
            out.mkdir(parents=True, exist_ok=True)
            if index.exists():
                parser.error("Use a fresh directory for each sample or --verify to check existing clips")
        results = prepare(out, rows, args.verify)
        if not args.verify:
            with TemporaryDirectory(dir=out) as folder:
                tmp = Path(folder) / "index.tsv"
                write_index(tmp, results)
                tmp.replace(index)
    except (ValueError, OSError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(len(results), "recordings checked")


if __name__ == "__main__":
    main()
