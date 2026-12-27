"""Paired reporting must not silently trade one unwanted activation for another."""
import json
import sys
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import compare_replays as comparison
import fetch_swipes
from report_videos import flat


def control(name, previous, now):
    return {"file": name, "camera": {
        "previous_verdict": "unwanted" if previous else "quiet",
        "previous_events": list(enumerate(previous)),
        "verdict": "unwanted" if now else "quiet", "events": list(enumerate(now)),
    }}


def test_compare_controls_per_recording_action_and_repetition():
    groups = [
        control("a", ["click"], []),
        control("b", [], ["click"]),
        control("c", ["scroll_up"], ["scroll_down"]),
        control("d", ["click"], ["click", "click"]),
        control("e", ["scroll_up", "scroll_up"], ["scroll_up"]),
    ]
    counts, flagged = comparison.differences(groups, "camera")
    assert counts == {"controls": 5, "earlier_triggers": 4, "triggers": 4, "newly_triggered": 1}
    assert flagged == ["b", "c", "d"]
    assert flat({**groups[3], "offline": groups[3]["camera"]})["camera_previous_events"] == "click@0.000"


def test_gains_do_not_hide_lost_hits_or_wrong_commands():
    rows = []
    for name, previous, current in [("a", "pass", "miss"), ("b", "miss", "pass"),
                                    ("c", "miss", "wrong"), ("d", "miss", "miss")]:
        rows.append({"file": name, "offline": {
            "previous_verdict": previous, "previous_events": [[.2, "history_back"]] if previous == "pass" else [],
            "verdict": current, "events": [] if current == "miss" else [[.2, "history_forward"]],
        }})
    counts, flagged = comparison.differences(rows, "offline")
    assert counts == {"gestures": 4, "gained": 1, "lost": 1}
    assert flagged == ["a", "c"]


def test_comparing_different_recordings_settings_or_models_fails():
    runtime = {"platform": "test", "python": "3.11", "packages": {}, "files": {"hand_landmarker.task": "old"}}
    receipt = {"sha256": "a", "settings": {"mirror": True}, "runtime": runtime}
    comparison.comparable({"clip": receipt}, {"clip": receipt})
    for change in ({"sha256": "b"}, {"settings": {"mirror": False}},
                   {"runtime": dict(runtime, files={"hand_landmarker.task": "new"})}):
        with pytest.raises(ValueError):
            comparison.comparable({"clip": receipt}, {"clip": {**receipt, **change}})


def test_checkpoint_must_match_output_and_receipt(tmp_path):
    path = tmp_path / "run.json"
    parts = tmp_path / "run.json.parts"
    parts.mkdir()
    result = {"name": "sample.mkv", "events": []}
    receipt = {"name": "sample.mkv", "sha256": "abc"}
    path.write_text(json.dumps([result]))
    with pytest.raises(ValueError, match="Incomplete"):
        comparison.verify(path)
    part = parts / (sha256(json.dumps(receipt, sort_keys=True).encode()).hexdigest() + ".json")
    part.write_text(json.dumps({"receipt": receipt, "result": result}))
    assert comparison.verify(path) == {"sample.mkv": receipt}
    path.write_text(json.dumps([dict(result, events=[[.1, "click"]])]))
    with pytest.raises(ValueError, match="Incomplete"):
        comparison.verify(path)
    part.write_text(json.dumps({"receipt": dict(receipt, sha256="other"), "result": result}))
    with pytest.raises(ValueError, match="key"):
        comparison.verify(path)


def test_interrupted_download_checks_each_completed_encode(tmp_path, monkeypatch):
    rows = [{"file": name, "sha256": "reference", "source_sha256": name} for name in ("a.mp4", "b.mp4")]
    source = Mock()
    source.side_effect = [b"clip one", OSError("connection failed"), b"clip two"]
    monkeypatch.setattr(fetch_swipes, "Ranges", lambda: type("Archive", (), {"source": source})())
    monkeypatch.setattr(fetch_swipes, "check_video", lambda _: None)
    monkeypatch.setattr(fetch_swipes, "transcode", lambda raw, target: target.write_bytes(raw))
    with pytest.raises(OSError, match="connection failed"):
        fetch_swipes.prepare(tmp_path, rows, False)
    results = fetch_swipes.prepare(tmp_path, rows, False)
    assert source.call_count == 3
    assert results[0]["sha256"] == sha256(b"clip one").hexdigest()
    fetch_swipes.write_index(tmp_path / "INDEX.tsv", results)
    assert fetch_swipes.prepare(tmp_path, rows, True) == results
    (tmp_path / "a.mp4").write_bytes(b"other")
    with pytest.raises(ValueError, match="Unexpected video hash"):
        fetch_swipes.prepare(tmp_path, rows, False)
