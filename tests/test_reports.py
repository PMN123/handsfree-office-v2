"""Check published results against source manifests without downloading media."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import report_videos as report
from fetch_swipes import selected


def read(name):
    with (report.DOCS / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t" if name.endswith(".tsv") else ","))


def test_fixed_video_sets_and_known_duplicate():
    labels = report.labels()
    assert Counter(r["split"] for r in labels.values()) == {
        "dev": 108, "holdout": 144, "everyday": 30, "mixed": 44,
    }
    assert [k for k, v in labels.items() if v["duplicate"]] == ["c01-u06-t3.mp4"]
    assert len({r["source_sha256"] for r in selected("all", "all")}) == 251
    assert len({r["sha256"] for r in read("observations.tsv")}) == 74
    assert Counter(r["pose"] for r in selected("postures", "all")) == {
        "index": 20, "tabs": 20, "zoom": 20, "pinch": 20,
    }
    postures = report.posture_labels()
    assert labels.keys().isdisjoint(postures)
    assert len({r["source_sha256"] for r in postures.values()}) == 80


def test_sequences_have_unique_inputs_and_two_speeds_share_the_same_examples():
    rows = read("sequences.tsv")
    assert len(rows) == len({row["pngs_sha256"] for row in rows}) == 763
    assert len({(row["split"], row["file"]) for row in rows}) == 763
    assert report.sequence_labels("slow").keys() == report.sequence_labels("fast").keys()
    assert {k: len(report.sequence_labels(k)) for k in report.SEQUENCES} == {
        "slow": 100, "fast": 100, "final": 299, "training": 64, "extra": 180, "check": 120,
    }
    assert Counter(r["expected"] for r in report.sequence_labels("final").values()) == {
        "history_back": 65, "history_forward": 59, "": 175,
    }


def test_results_tables_and_browser_agree():
    js = (ROOT / "desktop/results-data.js").read_text(encoding="utf-8")
    embedded = json.loads(js.split(" = ", 1)[1].strip().removesuffix(";"))
    rows = []
    for name, size in (("results.csv", 326), ("posture-results.csv", 80), ("guard.csv", 30),
                       ("sequence-results.csv", 863)):
        entries = read(name)
        assert len(entries) == size
        rows.extend(entries)
    assert len(embedded) == len(rows) == len({(r["split"], r["file"]) for r in rows})
    for entry, row in zip(embedded, rows):
        assert {k: "" if v is None else str(v) for k, v in report.flat(entry).items()} == row
        assert 0 < entry["camera"]["frames"] <= entry["offline"]["frames"]
        for key in ("camera", "offline"):
            assert 0 <= entry[key]["tracked"] <= entry[key]["frames"]
    assert {r["file"] for r in rows if r["split"] == "guarded"} == {
        r["file"] for r in rows if r["split"] == "everyday"
    }
    earlier = {r["file"]: r["revised"] for r in read("comparison.csv")}
    assert earlier == {r["file"]: r["offline_verdict"] for r in rows if r["split"] in {"dev", "holdout"}}


@pytest.mark.parametrize(("label", "events", "verdict"), [
    ("left", [], "miss"), ("left", ["history_back"], "pass"),
    ("right", ["history_back"], "wrong"), ("left", ["history_back", "click"], "multiple"),
    ("stop", [], "quiet"), ("thumb_up", ["click"], "unwanted"),
])
def test_sequences_measure_commands_over_the_whole_clip(label, events, verdict):
    row = {"expected": report.DIRECTION[label], "split": "sequence-training"}
    clip = {"frames": 30, "poses": {"none": 15, "open": 15}, "events": list(enumerate(events))}
    assert report.measure(clip, row)["verdict"] == verdict


def test_sweep_diagnostics_keep_interrupted_runs_and_opposite_directions_separate():
    row = {"file": "palm.mkv", "fps": 15, "frames": 5, "expected": "history_forward"}

    def measurements(positions, last="open"):
        frames = []
        for i, x in enumerate(positions):
            pose = "none" if x is None else last if i == len(positions) - 1 else "open"
            frames.append((i / 15, pose, None if x is None else [(x, .5)] * 21))
        return report.sweep_stats({"trace": frames, "poses": Counter(v[1] for v in frames)}, row)

    assert measurements([.1, .3, None, .6, .8]) == {
        "palm_run": 2, "travel_pct": 70., "continuous_pct": 0., "wide": False,
        "outer": False, "open_finish": False,
    }
    assert measurements([.1, .2, .3, .4, .5])["wide"]
    assert not measurements([.1, .2, .3, .4, .5])["outer"]
    assert not measurements([.2, .3, .5, .6, .9], "edge")["open_finish"]
    assert measurements([.2, .3, .5, .6, .9])["open_finish"]
    row["expected"] = "history_back"
    assert measurements([.2, .3, .5, .6, .9])["travel_pct"] == 0
    assert measurements([.9, .8, .7, .6, .3])["open_finish"]


def test_published_diagnostics_cover_both_successful_and_missed_swipes():
    rows = [r for r in read("sequence-results.csv") if r["split"] == "sequence-final"]
    for verdict, wide, outer, facing in (("pass", 50, 46, 46), ("miss", 28, 9, 7)):
        cases = [r for r in rows if r["offline_verdict"] == verdict]
        assert sum(r["offline_wide"] == "True" for r in cases) == wide
        assert sum(r["offline_outer"] == "True" for r in cases) == outer
        assert sum(r["offline_open_finish"] == "True" for r in cases) == facing
    assert all(not r["offline_palm_run"] for r in rows if not r["expected"])


def test_pose_matching_requires_consecutive_source_frames_in_the_window():
    row = {"file": "demo.mp4", "split": "postures", "fps": 30, "frames": 120,
           "start_frame": 10, "end_frame": 20, "pose": "zoom"}

    def result(indices):
        clip = {"pose_log": [[n / 30, "zoom"] for n in indices], "frames": len(indices),
                "events": [], "poses": {"zoom": len(indices)}}
        return report.measure(clip, row)

    assert result(range(10, 16))["verdict"] == "pass"
    assert result(range(14))["verdict"] == "miss"
    assert result(range(16, 22))["verdict"] == "miss"
    assert result([10, 11, 12, 14, 15, 16])["longest_run"] == 3
    with pytest.raises(ValueError, match="timestamp"):
        result([10, 10, 11, 12, 13, 14])


def test_inconsistent_settings_or_playback_speed_rejected(tmp_path):
    path = tmp_path / "clip.json"
    example = {"name": "clip", "mirrored": True, "point_scroll": False, "require_fist": False,
               "enabled": sorted(report.DEFAULTS), "frames": 30, "poses": {"open": 30}, "last_frame_s": 1.933}
    expected = {"clip": {"fps": 15, "expected": "history_back"}}
    path.write_text(json.dumps([example]))
    assert report.load([path], expected, False)["clip"] == example
    for changes in ({"last_frame_s": .967}, {"realtime": True}, {"enabled": ["zoom"]}, {"mirrored": False},
                    {"frames": 29}, {"point_scroll": True}, {"require_fist": True}):
        path.write_text(json.dumps([{**example, **changes}]))
        with pytest.raises(ValueError):
            report.load([path], expected, False)
    path.write_text(json.dumps([example]))
    with pytest.raises(ValueError):
        report.load([path], expected, False, guard=True)
    with pytest.raises(ValueError):
        report.load([path, path], expected, False)
