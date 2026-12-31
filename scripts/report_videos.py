"""Combine offline and real-time full reports without saving any landmark traces.

Use the fixed source manifests in docs/video. Generate a portable CSV and a
small local JS dataset for desktop/results.html. Missing clips, duplicates
and non-default recognition settings are errors.
"""
import argparse
import csv
import json
from collections import Counter
from math import isclose
from pathlib import Path

from score_swipes import DEFAULTS, score

DOCS = Path(__file__).resolve().parents[1] / "docs/video"


EVERYDAY = {"Everyday", "Pointing", "Typing", "Snapping", "Touchscreen", "Keyboard"}
# Mapping from report stem to source split and assumed playback rate.
SEQUENCES = {
    "final": ("final", 15), "slow": ("validation", 15), "fast": ("validation", 30),
    "training": ("dev", 15), "extra": ("extra", 15), "check": ("check", 15),
}
DIRECTION = {"left": "history_back", "right": "history_forward", "stop": "", "thumb_up": "", "thumb_down": ""}


def labels():
    entries = {}
    hashes = set()
    for stem in ("swipes", "observations"):
        with (DOCS / (stem + ".tsv")).open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                name = r["file"]
                if name in entries:
                    raise ValueError(f"Duplicate filename {name}")
                if stem == "swipes":
                    person = int(r["participant"])
                    initial = int(r["take"]) == (person + 1) % 3 + 1
                    r["batch"] = "first" if initial else "extra"
                    r["duplicate"] = r["source_sha256"] in hashes
                    hashes.add(r["source_sha256"])
                else:
                    r["split"] = "everyday" if r["group"] in EVERYDAY else "mixed"
                    r["batch"] = r["group"]
                    r["duplicate"] = False
                entries[name] = r
    return entries


def sequence_labels(stem):
    source, fps = SEQUENCES[stem]
    entries = {}
    with (DOCS / "sequences.tsv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["split"] != source:
                continue
            name = r["file"]
            if name in entries or r["label"] not in DIRECTION:
                raise ValueError(f"Invalid sequence {source}/{name}")
            entries[name] = {
                "file": name, "split": f"sequence-{stem}", "batch": r["label"],
                "expected": DIRECTION[r["label"]], "duplicate": False, "fps": fps, "frames": 30,
            }
    return entries


def sweep_stats(clip, row):
    """Describe observed motion in the labeled direction, independently of scoring.

    A continuous run here consists entirely of consecutive open/edge frames.
    The live recognizer has additional paths and checks. These measurements
    are practice cues and do not explain every individual decision.
    """
    trace = clip["trace"]
    if len(trace) != row["frames"] or Counter(pose for _, pose, _ in trace) != clip["poses"]:
        raise ValueError(f"Inconsistent trace for {row['file']}")
    right = row["expected"] == "history_forward"
    run = []
    longest = 0
    first = None
    whole = continuous = 0.
    outer = facing = False
    for index, (seconds, pose, points) in enumerate(trace):
        if not isclose(seconds, index / row["fps"], abs_tol=.002):
            raise ValueError(f"Invalid sweep timestamp for {row['file']}")
        if pose not in ("open", "edge"):
            run.clear()
            continue
        if not points or len(points) != 21:
            raise ValueError(f"Missing palm for {row['file']}")
        x = sum(points[i][0] for i in (0, 5, 9, 13, 17)) / 5
        if not -.03 <= x <= 1.03:
            raise ValueError(f"Invalid palm for {row['file']}")
        x = x if right else 1 - x
        first = x if first is None else min(first, x)
        whole = max(whole, x - first)
        run.append((seconds, x))
        longest = max(longest, len(run))
        for start, origin in run[:-4]:
            if .25 <= seconds - start <= 1.3:
                continuous = max(continuous, x - origin)
                if x - origin >= .30 and x >= 2 / 3:
                    outer = True
                    facing |= pose == "open"
    return {
        "palm_run": longest, "travel_pct": round(100 * whole, 1),
        "continuous_pct": round(100 * continuous, 1), "wide": continuous >= .30,
        "outer": outer, "open_finish": facing,
    }


def _valid_sequence_timing(clip, row, realtime):
    fps, frames = row["fps"], row.get("frames", 30)
    seconds = clip.get("last_frame_s")
    if type(seconds) not in (int, float) or not 0 <= seconds < frames / fps:
        return False
    # The camera can drop frames anywhere, including at the end. Its last
    # source frame must still leave room for every observation in the report.
    last = round(seconds * fps)
    earliest = clip["frames"] - 1 if realtime else frames - 1
    return earliest <= last < frames and isclose(seconds, last / fps, abs_tol=.002)


def load(files, expected, realtime, guard=False):
    clips = {}
    for report in files:
        for clip in json.loads(report.read_text(encoding="utf-8")):
            name = clip["name"]
            if name in clips:
                raise ValueError(f"Duplicate recording {name}")
            if (clip.get("realtime", False) is not realtime or clip["mirrored"] is not True
                    or clip["point_scroll"] is not False or set(clip["enabled"]) != DEFAULTS
                    or clip.get("require_fist", False) is not guard):
                raise ValueError(f"Unexpected settings for {name}")
            if clip["frames"] <= 0 or sum(clip["poses"].values()) != clip["frames"]:
                raise ValueError(f"Inconsistent frame count for {name}")
            row = expected.get(name, {})
            if ("expected" in row and row.get("split") != "wearable"
                    and not _valid_sequence_timing(clip, row, realtime)):
                raise ValueError(f"Unexpected playback rate for {name}")
            if not realtime and row.get("split", "").startswith("sequence-"):
                clip["sweep"] = dict.fromkeys(("palm_run", "travel_pct", "continuous_pct", "wide", "outer", "open_finish"))
                if row["expected"] and "trace" in clip:
                    clip["sweep"] = sweep_stats(clip, row)
            clip.pop("trace", None)
            clips[name] = clip
    if clips.keys() != expected.keys():
        raise ValueError(f"Unexpected or missing files {sorted(clips.keys() ^ expected.keys())[:5]}")
    return clips


def posture_labels():
    entries = {}
    with (DOCS / "postures.tsv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            name = row["file"]
            if name in entries or row["split"] != "postures" or row["pose"] not in {"index", "tabs", "zoom", "pinch"}:
                raise ValueError(f"Invalid posture {name}")
            entries[name] = dict(row, batch=row["pose"], duplicate=False)
    return entries


def posture_stats(clip, row):
    """Count consecutive matching source frames within the annotated interval."""
    timeline = clip["pose_log"]
    start, end = int(row["start_frame"]), int(row["end_frame"])
    if len(timeline) != clip["frames"] or Counter(pose for _, pose in timeline) != clip["poses"]:
        raise ValueError(f"Inconsistent pose log for {row['file']}")
    previous, run, best, matches = -1, 0, 0, 0
    for t, pose in timeline:
        frame = round(t * int(row["fps"]))
        if not previous < frame < int(row["frames"]):
            raise ValueError(f"Unexpected pose timestamp for {row['file']}")
        if start <= frame <= end and pose == row["pose"]:
            matches += 1
            run = run + 1 if frame == previous + 1 else 1
            best = max(run, best)
        else:
            run = 0
        previous = frame
    return {"match_frames": matches, "longest_run": best}


def measure(clip, row):
    stats = clip.get("sweep", {})
    if row["split"] == "postures":
        stats = posture_stats(clip, row)
        verdict = "pass" if stats["longest_run"] >= 6 else "miss"
    elif "class_id" in row:
        verdict = score(clip, row)["verdict"]
    elif row.get("expected"):
        actions = [action for _, action in clip["events"]]
        if not actions:
            verdict = "miss"
        elif len(actions) > 1:
            verdict = "multiple"
        else:
            verdict = "pass" if actions[0] == row["expected"] else "wrong"
    elif row["split"] in {"everyday", "guarded", "signs", "signs-guarded"} or "expected" in row:
        verdict = "unwanted" if clip["events"] else "quiet"
    else:
        verdict = "observed"
    return {
        "frames": clip["frames"], "tracked": clip["frames"] - clip["poses"].get("none", 0),
        "verdict": verdict, "events": clip["events"], **stats,
    }


def combine(row, offline, camera):
    if offline["frames"] != int(row.get("frames", offline["frames"])) or camera["frames"] > offline["frames"]:
        raise ValueError(f"Invalid frame counts for {row['file']}")
    if row["split"] == "postures":
        expected = row["pose"]
    elif "class_id" in row:
        expected = score(offline, row)["expected"]
    else:
        expected = row.get("expected", "")
    return {
        "file": row["file"], "split": row["split"], "batch": row["batch"], "duplicate": row["duplicate"],
        "expected": expected,
        "start": int(row["start_frame"]) if "class_id" in row else None,
        "end": int(row["end_frame"]) if "class_id" in row else None,
        "last_s": offline["last_frame_s"],
        "offline": measure(offline, row), "camera": measure(camera, row),
    }


def flat(record):
    result = {k: v for k, v in record.items() if k not in ("offline", "camera")}
    for mode in ("offline", "camera"):
        for k, v in record[mode].items():
            if k in ("events", "previous_events"):
                v = " ".join(f"{action}@{when:.3f}" for when, action in v)
            result[f"{mode}_{k}"] = v
    return result


def pair(manifest, offline, camera, *, guard=False):
    data = load(offline, manifest, False, guard)
    live = load(camera, manifest, True, guard)
    return [combine(row, data[name], live[name]) for name, row in manifest.items()]


def export(groups, output):
    output.mkdir(parents=True, exist_ok=True)
    for name, rows in groups.items():
        write_table(rows, output / name)
    records = [r for rows in groups.values() for r in rows]
    payload = ",\n".join(json.dumps(r, separators=(",", ":"), allow_nan=False) for r in records)
    (output / "results-data.js").write_text(
        "// Generated by scripts/report_videos.py\nwindow.gestureScores = [\n" + payload + "\n];\n",
        encoding="utf-8",
    )


def write_table(records, path):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=flat(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(flat(r) for r in records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", nargs="+", type=Path, required=True)
    parser.add_argument("--camera", nargs="+", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--swipes-only", action="store_true",
                        help="limit --offline and --camera to all 252 Cagliari swipe labels")
    parser.add_argument("--guard-offline", type=Path, help="same everyday activities with --require-fist")
    parser.add_argument("--guard-camera", type=Path)
    parser.add_argument("--postures-offline", type=Path, help="held poses with --pose-log")
    parser.add_argument("--postures-camera", type=Path)
    parser.add_argument("--sequences", type=Path, help="directory with {split}-{trace,realtime}.json reports")
    args = parser.parse_args()
    if bool(args.postures_offline) != bool(args.postures_camera):
        parser.error("Supply both posture reports or neither")
    if bool(args.guard_offline) != bool(args.guard_camera):
        parser.error("Supply both fist-lock reports or neither")
    try:
        manifest = labels()
        if args.swipes_only:
            if args.guard_offline:
                parser.error("Fist-lock comparison requires the everyday activities")
            manifest = {k: v for k, v in manifest.items() if "class_id" in v}
        records = pair(manifest, args.offline, args.camera)
        groups = {"results.csv": records}
        if args.postures_offline:
            groups["posture-results.csv"] = pair(posture_labels(), [args.postures_offline], [args.postures_camera])
        if args.guard_offline:
            everyday = {k: dict(v, split="guarded") for k, v in manifest.items() if v["split"] == "everyday"}
            groups["guard.csv"] = pair(everyday, [args.guard_offline], [args.guard_camera], guard=True)
        if args.sequences:
            sequences = []
            for stem in SEQUENCES:
                sequences.extend(pair(sequence_labels(stem), [args.sequences / f"{stem}-trace.json"],
                                      [args.sequences / f"{stem}-realtime.json"]))
            groups["sequence-results.csv"] = sequences
        export(groups, args.out)
    except (KeyError, OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    print(sum(not r["duplicate"] for r in records) + len(groups.get("posture-results.csv", [])), "distinct videos")
    for name, rows in groups.items():
        print(name, len(rows), "rows")


if __name__ == "__main__":
    main()
