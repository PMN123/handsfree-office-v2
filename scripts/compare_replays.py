"""Pair two detectors on identical recordings and flag newly triggered controls.

Supply the two output folders from replay_gestures.py --resume. See
docs/VIDEO_TESTS.md for the filename scheme. Only timing, action labels,
summary counts and hashes are exported. Do not publish checkpoint folders.
"""
import argparse
import csv
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

import report_videos as report

TABLES = {
    "swipes": "results.csv", "everyday": "results.csv", "mixed": "results.csv",
    "postures": "posture-results.csv", "guard": "guard.csv",
    **dict.fromkeys(report.SEQUENCES, "sequence-results.csv"),
    "fresh": "signs.csv", "signlock": "signs-guarded.csv",
    "speed": "speed-results.csv", "wearable": "bice-results.csv",
}
MODES = {"offline": "trace", "camera": "realtime"}
GUARDED = {"guard", "signlock"}


def labels(group):
    if group in report.SEQUENCES:
        return report.sequence_labels(group)
    if group == "speed":
        return {name: dict(row, split="sequence-speed", fps=30)
                for name, row in report.sequence_labels("final").items()}
    if group == "wearable":
        result = {}
        with (report.DOCS / "bice/manifest.tsv").open(newline="", encoding="utf-8") as source:
            for row in csv.DictReader(source, delimiter="\t"):
                name = row["file"]
                if name in result or row["expected"] != "history_forward" or row["mirrored_direction"] != "right":
                    raise ValueError(f"Invalid first-person label {name}")
                result[name] = dict(row, split="wearable", batch=row["condition"], duplicate=False)
        return result
    if group == "postures":
        return report.posture_labels()
    if group in ("fresh", "signlock"):
        split = "signs" if group == "fresh" else "signs-guarded"
        result = {}
        with (report.DOCS / "signs/manifest.tsv").open(newline="", encoding="utf-8") as source:
            for row in csv.DictReader(source, delimiter="\t"):
                name = row["file"]
                if row["expected"] != "none" or name in result:
                    raise ValueError(f"Invalid control {name}")
                result[name] = dict(row, split=split, batch=row["dataset"], duplicate=False)
                del result[name]["expected"]  # no instructed command
        return result
    groups = {"swipes": ("dev", "holdout"), "everyday": ("everyday",),
              "guard": ("everyday",), "mixed": ("mixed",)}
    return {name: dict(row, split="guarded") if group == "guard" else row
            for name, row in report.labels().items() if row["split"] in groups[group]}


def verify(path):
    """Check that each measurement came from its original resume receipt."""
    results = {clip["name"]: clip for clip in json.loads(path.read_bytes())}
    found = {}
    parts = path.with_name(path.name + ".parts")
    for part in parts.glob("*.json"):
        data = json.loads(part.read_bytes())
        receipt = data["receipt"]
        key = sha256(json.dumps(receipt, sort_keys=True).encode()).hexdigest()
        if part.stem != key:
            raise ValueError(f"Checkpoint does not match its key in {parts}")
        name = receipt["name"]
        if name in results and results[name] == data["result"]:
            if name in found:
                raise ValueError(f"Ambiguous checkpoint for {name}")
            found[name] = receipt
    if not results or results.keys() != found.keys():
        raise ValueError(f"Incomplete receipts for {path}. Run with --resume in a clean folder")
    return found


def comparable(before, after):
    if before.keys() != after.keys():
        raise ValueError("Different recordings")
    for name, left in before.items():
        right = after[name]
        if left["sha256"] != right["sha256"] or left["settings"] != right["settings"]:
            raise ValueError(f"Different inputs or settings for {name}")
        old, new = left["runtime"], right["runtime"]
        if (old["files"]["hand_landmarker.task"] != new["files"]["hand_landmarker.task"]
                or any(old[key] != new[key] for key in ("platform", "python", "packages"))):
            raise ValueError(f"Different tracking model or environment for {name}")


def compare(before, after, group, runtimes):
    manifest = labels(group)
    runs = []
    hashes = None
    for root in (before, after):
        paths = [root / f"{group}-{suffix}.json" for suffix in MODES.values()]
        inputs = []
        for path in paths:
            receipts = verify(path)
            for receipt in receipts.values():
                if runtimes.setdefault(root, receipt["runtime"]) != receipt["runtime"]:
                    raise ValueError(f"Mixed detector versions in {root}")
            current = {name: r["sha256"] for name, r in receipts.items()}
            if hashes is not None and current != hashes:
                raise ValueError(f"Inconsistent media bytes in {path}")
            hashes = current
            inputs.append(receipts)
        rows = report.pair(manifest, [paths[0]], [paths[1]], guard=group in GUARDED)
        runs.append((rows, inputs))
    (prior, old_inputs), (revised, new_inputs) = runs
    for old, new in zip(old_inputs, new_inputs, strict=True):
        comparable(old, new)
    for old, row in zip(prior, revised, strict=True):
        name = row["file"]
        if (old["file"] != name or old["offline"]["frames"] != row["offline"]["frames"]
                or old["last_s"] != row["last_s"]):
            raise ValueError(f"Different decoding for {name}")
        row["sha256"] = hashes[name]
        if group in ("fresh", "signlock", "wearable") and row["sha256"] != manifest[name]["sha256"]:
            raise ValueError(f"Unrecognized clip {name}")
        for mode in MODES:
            for field in ("verdict", "frames", "events"):
                row[mode]["previous_" + field] = old[mode][field]
    return revised


def differences(rows, mode):
    summary = Counter()
    regressions = []
    for row in rows:
        trial = row[mode]
        previous, current = trial["previous_verdict"], trial["verdict"]
        if previous == "observed":
            continue
        if previous in ("quiet", "unwanted"):
            old = Counter(action for _, action in trial["previous_events"])
            new = Counter(action for _, action in trial["events"])
            summary["controls"] += 1
            summary["earlier_triggers"] += bool(old)
            summary["triggers"] += bool(new)
            summary["newly_triggered"] += bool(new and not old)
            # A different action, or an extra occurrence, is worth flagging
            # even on a control that was already noisy.
            if new - old:
                regressions.append(row["file"])
        else:
            summary["gestures"] += 1
            summary["gained"] += previous != "pass" and current == "pass"
            summary["lost"] += previous == "pass" and current != "pass"
            if current != "pass" and (previous == "pass" or
                    [a for _, a in trial["events"]] != [a for _, a in trial["previous_events"]]):
                regressions.append(row["file"])
    return summary, regressions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", nargs="+", choices=TABLES, default=list(TABLES))
    parser.add_argument("--check", action="store_true", help="exit nonzero on any flagged regression")
    args = parser.parse_args()
    tables, runtimes = {}, {}
    failed = False
    for group in dict.fromkeys(args.only):
        rows = compare(args.before, args.after, group, runtimes)
        tables.setdefault(TABLES[group], []).extend(rows)
        for mode in MODES:
            counts, flagged = differences(rows, mode)
            print(group, mode, dict(counts), "review", flagged)
            failed |= bool(flagged)
    report.export(tables, args.out)
    if args.check and failed:
        parser.exit(1, "Review the listed clips before replacing the reference results.\n")


if __name__ == "__main__":
    main()
