"""Re-encode the first 36 development clips to test low-resolution and low-FPS input."""
import argparse
import csv
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from fetch_swipes import selected
from replay_gestures import evaluate
from score_swipes import score

# Each variant uses the same 4 s of motion. Decode with the real tracker.
CONDITIONS = {
    "360p30": "scale=640:360:flags=area",
    "360p15": "scale=640:360:flags=area,select='not(mod(n,2))',setpts=N/(15*TB)",
    "dim360p30": "scale=640:360:flags=area,eq=brightness=-0.25:contrast=0.65",
}


def run(folder, row, temp, condition):
    path = folder / row["file"]
    fps = 15 if condition == "360p15" else 30
    with TemporaryDirectory(dir=temp) as tmp:
        output = Path(tmp) / path.name
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-n", "-threads", "2", "-i", str(path),
            "-map", "0:v:0", "-an", "-vf", CONDITIONS[condition], "-r", str(fps),
            "-c:v", "libx264", "-threads", "2", "-crf", "22", "-pix_fmt", "yuv420p",
            "-map_metadata", "-1", str(output),
        ], check=True)
        result = evaluate(output)
    if result["frames"] != fps * 4:
        raise ValueError(f"Unexpected frame count for {path.name}")
    # Action times stay in seconds. Score against the same 30 Hz source labels.
    return {"variant": condition, **score(result, row)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="the first 36 dev clips from fetch_swipes.py")
    parser.add_argument("csv", type=Path, help="new report path")
    args = parser.parse_args()
    if args.csv.exists():
        parser.error("Choose a new output file")
    labels = list(selected("first", "dev"))
    if len(labels) != 36 or not all((args.folder / row["file"]).is_file() for row in labels):
        parser.error("Missing development clips")
    rows = []
    for condition in CONDITIONS:
        data = [run(args.folder, row, args.csv.parent, condition) for row in labels]
        print(condition, dict(Counter(r["verdict"] for r in data)), flush=True)
        rows.extend(data)
    with args.csv.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
