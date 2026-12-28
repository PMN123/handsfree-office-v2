"""Evaluate local gesture videos without opening a webcam or controlling a desktop."""
import argparse
import json
import platform
import sys
from collections import Counter
from hashlib import file_digest, sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event
from time import perf_counter

SERVER = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER))
from optical_flow import MotionTracker
from playback import MockCamera, frames
from recognizer import GESTURE_OPTIONS, GestureRecognizer, gesture_selection


def evaluate(filename, *, mirror=True, point_scroll=False, trace=False, enabled=GESTURE_OPTIONS,
             require_fist=False, pose_log=False):
    detector = GestureRecognizer(point_scroll=point_scroll, enabled=enabled, require_fist=require_fist)
    poses, guard = Counter(), Counter()
    events, samples, timeline = [], [], []
    started = perf_counter()
    duration = 0
    motion = MotionTracker() if "open" in enabled else None
    for seconds, points, aspect in frames(filename, mirror=mirror, motion=motion):
        duration = round(seconds, 3)
        measurement = motion.sample if motion else None
        for action in detector.update(points, seconds, aspect_ratio=aspect, motion=measurement):
            events.append([duration, action])
        poses[detector.pose] += 1
        if pose_log:
            timeline.append([duration, detector.pose])
        guard[detector.guard] += 1
        if trace:
            xy = None if not points else [[round(x, 5), round(y, 5)] for x, y in points]
            samples.append([duration, detector.pose, xy])
    for action in detector.reset():
        events.append([duration, action])
    total = sum(poses.values())
    return {
        "name": Path(filename).name, "frames": total, "last_frame_s": duration,
        "aspect": round(aspect, 5), "mirrored": mirror, "point_scroll": point_scroll,
        "require_fist": require_fist, "guard": dict(guard),
        "poses": dict(poses), "events": events, "enabled": sorted(enabled),
        "processing_s": round(perf_counter() - started, 3),
        **({"trace": samples} if trace else {}),
        **({"pose_log": timeline} if pose_log else {}),
    }


def realtime(filename, *, point_scroll=False, enabled=GESTURE_OPTIONS, require_fist=False, pose_log=False):
    """Exercise Capture → Observer → action callback at source speed."""
    # Import native libraries before timing the camera, especially on the first
    # run when MediaPipe creates an on-disk font cache.
    import cv2  # noqa: F401
    import mediapipe  # noqa: F401

    finished = Event()
    status, events, timeline = [], [], []
    poses, guard = Counter(), Counter()
    started = perf_counter()

    def complete(reason):
        status.append(reason)
        finished.set()

    def observed(points, aspect, pose):
        poses[pose] += 1
        if pose_log:
            timeline.append([round(camera.position, 3), pose])
        guard[camera.guard] += 1

    camera = MockCamera(
        filename=filename, point_scroll=point_scroll, enabled=enabled, require_fist=require_fist,
        on_frame=observed,
        on_action=lambda name: events.append([round(camera.position, 3), name]),
        on_error=complete,
    )
    try:
        if not camera.start():
            raise RuntimeError(f"Could not start playback of {filename}")
        while not finished.wait(1):
            pass  # the same watchdog as the webcam terminates stalled playback
        if status != ["playback_finished"]:
            raise RuntimeError(f"Playback failed: {status}")
    finally:
        camera.stop()
    return {
        "name": Path(filename).name, "frames": sum(poses.values()),
        "last_frame_s": round(camera.position, 3),
        "mirrored": True, "point_scroll": point_scroll, "require_fist": require_fist,
        "guard": dict(guard),
        "poses": dict(poses), "events": events, "realtime": True, "enabled": sorted(enabled),
        **({"pose_log": timeline} if pose_log else {}),
        "processing_s": round(perf_counter() - started, 3),
    }


def checksum(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def environment():
    # Do not mix measurements across detector, model or runtime changes.
    sources = [Path(__file__), SERVER / "gestures.py", SERVER / "playback.py",
               SERVER / "optical_flow.py", SERVER / "sweeps.py", SERVER / "recognizer.py",
               SERVER / "models/hand_landmarker.task"]
    return {
        "files": {path.name: checksum(path) for path in sources},
        "platform": platform.platform(), "python": platform.python_version(),
        "packages": {key: version(key) for key in ("mediapipe", "opencv-contrib-python", "numpy")},
    }


def save_json(path, data):
    # A reader must never see a partially written checkpoint.
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False)
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as tmp:
        tmp.write(payload)
    saved = Path(tmp.name)
    try:
        saved.replace(path)
    finally:
        saved.unlink(missing_ok=True)


def run_clip(file, settings, *, cache=None, runtime=None):
    options = dict(settings, enabled=sorted(settings["enabled"]))
    if cache is not None:
        receipt = {"runtime": runtime, "settings": options, "name": file.name, "sha256": checksum(file)}
        key = sha256(json.dumps(receipt, sort_keys=True).encode()).hexdigest()
        entry = cache / (key + ".json")
        if entry.is_file():
            saved = json.loads(entry.read_text(encoding="utf-8"))
            if saved.get("receipt") != receipt or saved.get("result", {}).get("name") != file.name:
                raise ValueError("Invalid checkpoint. Use a new report path")
            print(f"Resuming {file.name} from checkpoint", flush=True)
            return saved["result"]
    kwargs = {key: value for key, value in options.items() if key != "realtime"}
    result = (realtime if settings["realtime"] else evaluate)(file, **kwargs)
    if cache is not None:
        if checksum(file) != receipt["sha256"]:
            raise ValueError("Recording changed during playback")
        save_json(entry, {"receipt": receipt, "result": result})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--as-recorded", action="store_true",
                        help="do not mirror (default matches the webcam)")
    parser.add_argument("--only", type=gesture_selection, default=GESTURE_OPTIONS, metavar="GESTURES",
                        help="only score actions for camera gestures from " + ", ".join(sorted(GESTURE_OPTIONS)))
    parser.add_argument("--point-scroll", action="store_true")
    parser.add_argument("--require-fist", action="store_true", help="require a still fist before each action")
    parser.add_argument("--json", type=Path, help="write a local report, no images or audio")
    parser.add_argument("--resume", action="store_true",
                        help="reuse matching checkpoints in a .parts folder next to --json")
    parser.add_argument("--pose-log", action="store_true", help="include pose names and times, without coordinates")
    parser.add_argument("--trace", action="store_true", help="include normalized joint trajectories in JSON")
    parser.add_argument("--realtime", action="store_true",
                        help="play at original speed through the full threaded webcam adapter")
    args = parser.parse_args()
    if args.realtime and (args.as_recorded or args.trace):
        parser.error("Real-time playback mirrors the webcam and omits joint traces")
    if args.json and (args.json.resolve() in {f.resolve() for f in args.files}
                      or args.json.is_symlink() or (args.json.exists() and not args.json.is_file())):
        parser.error("Choose a separate output file")
    if (args.trace or args.pose_log) and not args.json:
        parser.error("--trace and --pose-log need --json")
    settings = {"realtime": args.realtime, "enabled": args.only, "point_scroll": args.point_scroll,
                "require_fist": args.require_fist, "pose_log": args.pose_log}
    if not args.realtime:
        settings.update(mirror=not args.as_recorded, trace=args.trace)
    cache = runtime = None
    if args.resume:
        if not args.json or args.json.exists():
            parser.error("--resume needs an unused --json path. The completed report will appear there")
        if len({f.name for f in args.files}) != len(args.files):
            parser.error("Provide a distinct filename for each recording in a batch")
        cache = args.json.with_name(args.json.name + ".parts")
        try:
            runtime = environment()
            cache.mkdir(mode=0o700, exist_ok=True)
        except (OSError, ImportError) as exc:
            parser.error(f"Check your desktop setup and output folder ({exc})")
    runs = []
    for file in args.files:
        try:
            result = run_clip(file, settings, cache=cache, runtime=runtime)
        except (OSError, ValueError, RuntimeError) as exc:
            parser.error(f"{file.name} · {exc}")
        runs.append(result)
        counts = Counter(action for t, action in result["events"])
        print(f"{file.name}  {result['frames']} frames  poses {result['poses']}  actions {dict(counts)}", flush=True)
    if args.json:
        save_json(args.json, runs)


if __name__ == "__main__":
    main()
