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
                       ("sequence-results.csv", 863), ("signs.csv", 174),
                       ("signs-guarded.csv", 174), ("speed-results.csv", 299),
                       ("bice-results.csv", 46)):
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
    paired = {r["file"]: r for r in rows if r["split"] in {"dev", "holdout"}}
    assert earlier.keys() == paired.keys()
    # The same old detector has one changed result after re-encoding.
    # Compare the two detectors on the exact same inputs in the new run.
    assert {n for n, v in earlier.items() if paired[n]["offline_previous_verdict"] != v} == {"c05-u18-t3.mp4"}
    assert paired["c05-u18-t3.mp4"]["sha256"] != report.labels()["c05-u18-t3.mp4"]["sha256"]
    assert {n for n, r in paired.items() if r["offline_previous_verdict"] != r["offline_verdict"]} == {
        "c01-u10-t3.mp4", "c01-u13-t1.mp4",
    }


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
    for field, verdict, wide, outer, facing in (
        ("offline_previous_verdict", "pass", 50, 46, 46), ("offline_previous_verdict", "miss", 28, 9, 7),
        ("offline_verdict", "pass", 77, 55, 53), ("offline_verdict", "miss", 1, 0, 0),
    ):
        cases = [r for r in rows if r[field] == verdict]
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


@pytest.mark.parametrize(("stem", "other_fps"), [("slow", 30), ("fast", 15)])
def test_realtime_sequence_timing_allows_drops_but_rejects_swapped_speeds(tmp_path, stem, other_fps):
    name = "val-001-left.mkv"
    row = report.sequence_labels(stem)[name]
    fps = row["fps"]
    path = tmp_path / "camera.json"

    def load(frames, last):
        clip = {"name": name, "mirrored": True, "point_scroll": False, "realtime": True,
                "enabled": sorted(report.DEFAULTS), "frames": frames, "poses": {"open": frames},
                "last_frame_s": last, "events": []}
        path.write_text(json.dumps([clip]))
        return report.load([path], {name: row}, True)[name]

    # The dropped frame can be in the middle or at the very end.
    for count, index in ((30, 29), (29, 29), (29, 28), (1, 0)):
        assert load(count, round(index / fps, 3))["frames"] == count
    for count, last in ((30, round(29 / other_fps, 3)), (29, 27 / fps), (29, 30 / fps),
                        (25, 27.5 / fps), (1, -.001), (1, None), (1, False), (1, "0"),
                        (1, float("nan")), (1, float("inf"))):
        with pytest.raises(ValueError, match="playback rate"):
            load(count, last)


@pytest.mark.parametrize("mode", ["offline", "camera"])
@pytest.mark.parametrize(("table", "group", "prior", "current", "scrolls"), [
    ("sequence-results.csv", "sequence-final", 54, 105, 3),
    ("speed-results.csv", "sequence-speed", 60, 100, 1),
])
def test_each_recovered_swipe_is_correct_with_no_new_control_events(mode, table, group, prior, current, scrolls):
    rows = {r["file"]: r for r in read(table) if r["split"] == group}
    assert rows.keys() == report.sequence_labels("final").keys()
    assert sum(int(r[mode + "_frames"]) for r in rows.values()) == 8970
    passed = []
    for prefix, target in (("_previous_", prior), ("_", current)):
        hits, false = set(), {}
        for name, row in rows.items():
            events = [item.split("@")[0] for item in row[mode + prefix + "events"].split()]
            if events and row["expected"]:
                assert events == [row["expected"]]
                hits.add(name)
            elif events:
                false[name] = events
        assert len(hits) == target
        passed.append(hits)
        assert false == {"train-077-stop.mkv": ["scroll_up"] * scrolls}
    assert passed[0] < passed[1]


@pytest.mark.parametrize("mode", ["camera", "offline"])
def test_control_clip_ids_and_action_counts_cannot_trade_off(mode):
    rows = [r for table in ("sequence-results.csv", "results.csv", "signs.csv") for r in read(table)
            if not r["expected"] and r["split"] not in ("sequence-fast", "mixed")]
    assert len(rows) == len({(r["split"], r["file"]) for r in rows}) == 653
    counts = Counter()
    for row in rows:
        earlier, current = [Counter(x.split("@")[0] for x in row[mode + key].split())
                            for key in ("_previous_events", "_events")]
        assert not current - earlier, row["file"]
        counts.update(old_clips=bool(earlier), new_clips=bool(current),
                      old_events=earlier.total(), new_events=current.total())
    assert counts == {"old_clips": 40, "new_clips": 37, "old_events": 70, "new_events": 66}


def test_independent_sources_and_guard_use_the_same_media():
    signs, wearable = read("signs/manifest.tsv"), read("bice/manifest.tsv")
    assert len({r["frames_sha256"] for r in signs}) == len(signs) == 174
    assert len({r["participant"] for r in wearable}) == 23
    assert len({r["sha256"] for r in signs + wearable}) == 220
    for table, manifest, count in (("signs.csv", signs, 11435), ("signs-guarded.csv", signs, 11435),
                                   ("bice-results.csv", wearable, 3062)):
        results = read(table)
        assert {r["file"]: r["sha256"] for r in results} == {r["file"]: r["sha256"] for r in manifest}
        assert sum(int(r["offline_frames"]) for r in results) == count
    for mode in ("offline", "camera"):
        assert all(not r[mode + "_events"] for r in read("signs-guarded.csv") + read("guard.csv"))
        assert sum(bool(r[mode + "_events"]) for r in read("signs.csv")) == 35
        assert sum(r[mode + "_verdict"] == "pass" for r in read("bice-results.csv")) == 39
