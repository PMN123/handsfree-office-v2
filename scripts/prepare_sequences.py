"""Remux local Gesture Recognition PNGs from imsparsh. No resampling or OS input."""
import argparse
import csv
import subprocess
from collections import Counter
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from zipfile import ZipFile

CLASSES = ("left", "right", "stop", "thumb_down", "thumb_up")


def ordinal(name):
    return int(Path(name).stem.rsplit("_", 1)[-1])


def select_rows(archive, sample):
    source = "val" if sample == "validation" else "train"
    manifest = f"{source}.csv"
    if archive.getinfo(manifest).file_size > 100_000:
        raise ValueError("Unexpected manifest size")
    rows = list(csv.reader(archive.read(manifest).decode().splitlines(), delimiter=";"))
    total = 100 if source == "val" else 663
    if (len(rows) != total or any(len(r) != 3 or r[2] not in set("01234") for r in rows)
            or len({r[0] for r in rows}) != total):
        raise ValueError("Unexpected sequence manifest")
    if source == "val":
        if Counter(r[2] for r in rows) != dict(zip("01234", (18, 23, 22, 21, 16))):
            raise ValueError("Unexpected validation classes")
        return source, rows
    rows.sort()
    if sample == "dev":
        return source, rows[:64]
    if sample == "check":
        return source, rows[-120:]
    selected = []
    for _, entries in groupby(rows[64:-120], key=lambda r: r[0].split("_")[1]):
        day = list(entries)
        selected.extend(day[:60] if sample == "extra" else day[60:])
    return source, selected


def make_sequence(archive, folder, label, output, fps, index, source):
    names = sorted((n for n in archive.namelist() if n.startswith(f"{source}/{folder}/") and n.endswith(".png")),
                   key=ordinal)
    if len(names) != 30 or len(set(map(ordinal, names))) != 30:
        raise ValueError(f"Expected 30 distinct frames in {folder}")
    if any(archive.getinfo(n).file_size > 2_000_000 for n in names):
        raise ValueError("Unexpectedly large frame")
    data = b"".join(archive.read(n) for n in names)
    name = f"{source}-{index:03d}-{label}.mkv"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "image2pipe", "-framerate", str(fps),
        "-vcodec", "png", "-i", "pipe:0", "-an", "-c:v", "copy", "-n", str(output / name),
    ], input=data, check=True)
    return name, folder, label, fps, sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Gesture Recognition dataset ZIP from Kaggle")
    parser.add_argument("out", type=Path, help="new output folder, outside this repository")
    parser.add_argument("--sample", choices=("validation", "dev", "check", "extra", "final"), default="validation")
    parser.add_argument("--fps", type=int, choices=(15, 30), default=15)
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        source, rows = select_rows(archive, args.sample)
        args.out.mkdir(parents=True, exist_ok=False)
        with (args.out / "labels.csv").open("x", newline="", encoding="utf-8") as file:
            writer = csv.writer(file, lineterminator="\n")
            writer.writerow(("file", "source", "label", "fps", "pngs_sha256"))
            for i, (folder, _, kind) in enumerate(rows, 1):
                writer.writerow(make_sequence(archive, folder, CLASSES[int(kind)], args.out, args.fps, i, source))
    print("Prepared", len(rows), "sequences at", args.fps, "fps")


if __name__ == "__main__":
    main()
