"""Resumable evaluation must not reuse another recording or configuration."""
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import replay_gestures as replay


def test_interrupted_run_reuses_only_finished_clips(tmp_path, monkeypatch):
    inputs = [tmp_path / "one.mp4", tmp_path / "two.mp4"]
    for path in inputs:
        path.write_bytes(b"example")
    result = {"frames": 1, "poses": {"none": 1}, "events": []}
    first, second = [dict(result, name=path.name) for path in inputs]
    evaluate = Mock(side_effect=[first, RuntimeError("stalled"), second])
    monkeypatch.setattr(replay, "realtime", evaluate)
    monkeypatch.setattr(replay, "environment", lambda: {"packages": {}})
    dest = tmp_path / "batch.json"
    monkeypatch.setattr(sys, "argv", ["replay", "--resume", "--realtime", "--pose-log", "--json",
                                      str(dest), *(str(p) for p in inputs)])
    with pytest.raises(SystemExit):
        replay.main()
    assert not dest.exists()
    assert len(list((tmp_path / "batch.json.parts").glob("*.json"))) == 1
    replay.main()
    assert [call.args[0].name for call in evaluate.call_args_list] == ["one.mp4", "two.mp4", "two.mp4"]
    assert all(call.kwargs["pose_log"] for call in evaluate.call_args_list)
    assert json.loads(dest.read_text()) == [first, second]
    with pytest.raises(SystemExit):
        replay.main()
    assert evaluate.call_count == 3


def test_cache_keys_cover_model_settings_and_recording(tmp_path, monkeypatch):
    media = tmp_path / "one.mp4"
    media.write_bytes(b"one")
    run = Mock(return_value={"name": media.name, "frames": 50})
    monkeypatch.setattr(replay, "evaluate", run)
    settings = {"enabled": frozenset({"tabs", "index"}), "realtime": False, "require_fist": False}
    replay.run_clip(media, settings, cache=tmp_path, runtime={"model": "A"})
    replay.run_clip(media, settings, cache=tmp_path, runtime={"model": "A"})
    assert run.call_count == 1
    replay.run_clip(media, settings, cache=tmp_path, runtime={"model": "B"})
    replay.run_clip(media, dict(settings, require_fist=True), cache=tmp_path, runtime={"model": "A"})
    media.write_bytes(b"two")
    replay.run_clip(media, settings, cache=tmp_path, runtime={"model": "A"})
    assert run.call_count == 4


def test_checkpoint_rejects_input_changed_during_decode(tmp_path, monkeypatch):
    media = tmp_path / "one.mp4"
    media.write_bytes(b"one")

    def modify(path, **kwargs):
        path.write_bytes(b"modified")
        return {"name": path.name}

    monkeypatch.setattr(replay, "evaluate", modify)
    with pytest.raises(ValueError, match="changed"):
        replay.run_clip(media, {"enabled": ["index"], "realtime": False}, cache=tmp_path, runtime={})
    assert not list(tmp_path.glob("*.json"))


def test_invalid_json_does_not_damage_a_previous_report(tmp_path):
    report = tmp_path / "report.json"
    replay.save_json(report, [1])
    with pytest.raises(ValueError):
        replay.save_json(report, [float("nan")])
    assert json.loads(report.read_text(encoding="utf-8")) == [1]
