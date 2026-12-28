"""Score the Cagliari swipe subset against annotated intervals and directions.

Pass the labeled manifest and JSON from replay_gestures.py. Only one intended
action is allowed per clip, including preparation, return and resting poses.
"""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

DEFAULTS = {"index", "pinky", "pinch", "tabs", "open", "zoom", "switch"}

# Expected labels are in MIRRORED webcam coordinates. Horizontal class
# directions were checked visually on the development participants.
EXPECTED = {1: "history_back", 2: "history_forward", 5: "prev_tab", 6: "next_tab"}


def score(clip, row):
    if clip.get("mirrored") is not True or clip.get("point_scroll") is not False or clip.get("require_fist", False):
        raise ValueError("Use the standard mirrored camera and default scrolling")
    if set(clip.get("enabled", DEFAULTS)) != DEFAULTS:
        raise ValueError("Enable every gesture before scoring")
    fps, first, last = (int(row[key]) for key in ("fps", "start_frame", "end_frame"))
    expected = EXPECTED[int(row["class_id"])]
    actions = [(round(t * fps), name) for t, name in clip["events"]]
    # Small lead for frame numbering and onset ambiguity. Allow 200 ms of
    # recognition delay after the labeled movement. Score the entire video.
    if not actions:
        verdict = "miss"
    elif len(actions) > 1:
        verdict = "multiple"
    elif actions[0][1] != expected:
        verdict = "wrong"
    elif not first - 2 <= actions[0][0] <= last + round(.2 * fps):
        verdict = "timing"
    else:
        verdict = "pass"
    return {
        "file": clip["name"], "split": row["split"], "expected": expected,
        "start": first, "end": last, "frames": clip["frames"], "verdict": verdict,
        "detected": " ".join(f"{a}@{n}" for n, a in actions),
    }


def evaluate(manifest, clips, split):
    selected = [row for row in manifest if split == "all" or row["split"] == split]
    labels = {row["file"]: row for row in selected}
    if len(labels) != len(selected):
        raise ValueError("Each label must have a distinct filename")
    samples = {clip["name"]: clip for clip in clips}
    if not labels or samples.keys() != labels.keys() or len(samples) != len(clips):
        raise ValueError("Include each recording from the selected split once")
    for key in sorted(labels):
        clip, row = samples[key], labels[key]
        count = int(row["frames"])
        if not 0 < clip["frames"] <= count or (not clip.get("realtime") and clip["frames"] != count):
            raise ValueError(f"Invalid frame count for {key}")
        yield score(clip, row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="tab-separated source manifest")
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--split", choices=("dev", "holdout", "all"), default="dev")
    parser.add_argument("--csv", type=Path, help="write per-clip verdicts")
    args = parser.parse_args()
    if args.csv and args.csv.resolve() in {f.resolve() for f in [args.manifest, *args.reports]}:
        parser.error("Choose a separate output file")
    clips = [clip for file in args.reports for clip in json.loads(file.read_text(encoding="utf-8"))]
    try:
        with args.manifest.open(encoding="utf-8", newline="") as f:
            rows = list(evaluate(csv.DictReader(f, delimiter="\t"), clips, args.split))
    except (ValueError, KeyError) as exc:
        parser.error(str(exc))
    for split in ("dev", "holdout"):
        subset = [r for r in rows if r["split"] == split]
        if not subset:
            continue
        print(split, len(subset), "clips", dict(Counter(r["verdict"] for r in subset)))
        for action in EXPECTED.values():
            print(" ", action, dict(Counter(r["verdict"] for r in subset if r["expected"] == action)))
    if args.csv:
        with args.csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
