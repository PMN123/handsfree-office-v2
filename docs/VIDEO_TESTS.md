# HandsFree recorded-camera evaluation

These are the [December 27 benchmark results](https://github.com/PMN123/handsfree-office-v2/commit/9286630e1892d5ef3f7cfa2796908274ab0ae372).
The later fix for losing sight of a held fist has separate [synthetic tests](../tests/test_gestures.py).
The recorded benchmark has not been rerun for that fix.

[Open a local replay](../README.md#replay-a-recording) · [Per-clip results](video/sequence-results.csv) · [Run your own clip](#try-it-locally)

**105 of 124 swipes passed, up from 54.** The [same 299 recordings](video/sequence-results.csv) ran on both versions at an assumed 15 fps. The new detector kept all 54 passes and recovered 51 misses. Every success produced exactly one command in the intended direction. All remaining 19 failures were misses. The every-frame and real-time runs agreed on every action and its time. Both versions processed all 8,970 frames.

**The same 174 of 175 controls stayed quiet.** Both versions scrolled up at 0.600, 0.800 and 1.000 seconds on `train-077-stop.mkv`. This counts as one false-positive clip and three commands. Checking individual recordings matters because two versions could have the same error count on different clips.

[![Swipe comparison showing 51 recovered gestures, 105 correct and 174 quiet controls](images/results.png)](video/sequence-results.csv)

In the local [results viewer](../desktop/results.html), choose **51 recovered** to see just the newly recognized swipes. Open any row to inspect commands and times for either detector. **Real time** exercises the threaded mock camera. **Every frame** includes the frames that the real-time player might drop.

## Results at a glance

Measured December 27, 2026 on an Apple silicon Mac. The Android and iPhone remotes both use this desktop detector. No physical phone, live webcam or desktop input was involved in the measurements.

| Real-time test | Earlier | Current | Scoring |
| --- | ---: | ---: | --- |
| Short swipes at 15 fps | 54 / 124 | **105 / 124** | One correct command |
| Same swipes at 30 fps | 60 / 124 | **100 / 124** | One correct command |
| Stop and thumb gestures at either speed | 174 / 175 | **174 / 175** | No command |
| Cagliari instructed swipes | 121 / 144 | **123 / 144** | Correct command inside the timing window |
| Cagliari held poses | 78 / 80 | **78 / 80** | Requested shape for six consecutive frames |
| BiCE-HG first-person swipes | 33 / 46 | **39 / 46** | One Forward command |
| Everyday activity | 28 / 30 | **30 / 30** | No command |
| Signing | 138 / 174 | **139 / 174** | No command |
| Signing with fist lock | 174 / 174 | **174 / 174** | No command |

The 299-clip test was reserved for the **earlier** detector. Its scores and failure patterns were known before this revision. We used the other 464 short sequences, development swipes and activity examples to design the changes. We fixed the new rules before running the 299 clips, the 174 new signing videos or the 46 new first-person swipes through them. The first two speeds are replays of the same material. Do not treat them as independent evidence.

Across the 449 stop and thumb sequences at 15 fps, 30 everyday activities and 174 signing videos, **no previously quiet control started issuing commands**. The number of recordings with any command fell from 40 to 37 out of 653. They produced 70 and 66 commands respectively. These activities have very different error rates, and many clips are related. This comparison measures regressions on this collection. Everyday risk depends on how the camera is used.

The input pool has 625 distinct video sources and 763 distinct 30-image sequences. Including duplicate labels, speed and guard comparisons, there are **1,992 paired rows**. The [report generator](../scripts/report_videos.py) records both modes for each detector. Of 142,956 frames, the real-time camera processed 142,876 with the earlier detector and 142,914 with the current one. Both detectors agreed with their respective every-frame runs on all 1,992 verdicts. With the current detector, two development clips issued the same command one frame later in real time. All other commands and times matched. The demo reels are excerpts. The separate lighting and resolution experiments are outside these counts.

### How recognition changed

The [standard recognizer](../server/recognizer.py) still decides first. For browser history, the middle fingertip must be above the wrist. This prevents a hand sliding across a keyboard from navigating. The same movement still suppresses a return stroke and a long hold at the end of the swipe.

1. [Track the four knuckles](../server/sweeps.py). A continuous, mostly level sweep can now count when all four knuckles move together, even if the fingertips are briefly clipped. The path clears on missing hand geometry, implausible jumps and long frame gaps.
2. [Measure image motion](../server/optical_flow.py). The optional OpenCV tracker keeps one reduced grayscale image per running camera. It measures movement in a 32 × 24 grid and passes six numbers to the detector. When blur interrupts a pose, it checks agreement between the moving region and at least four visible open or edge-on palms. A hand must be visible at the finish. A pan, pixels alone or a closed fist cannot qualify through this path.
3. Respect the camera controls. The supplemental paths are disabled when browser history is off, a scroll or switcher is active, the camera is locked or a swipe is cooling down. They issue the same Back and Forward commands as before. Camera images and flow fields do not travel to the phone.

As a diagnostic, we replayed the same full-precision landmark observations without the optical-flow input. That recovered 41 of the 51 additional swipes, reaching 95 of 124. The full detector retained all 95 and recovered 10 more. The same control clip was the only failure in both configurations.

### How the mock camera works

[OpenCV and MediaPipe](../server/gestures.py) decode a local video frame, mirror it, convert it to RGB and locate 21 landmarks on one hand. [Playback](../server/playback.py) uses presentation timestamps and falls back to the nominal rate if they stall. The [recognizer](../server/recognizer.py) accounts for aspect ratio, uses palm-relative distances and checks pose stability, direction, time and release. No classifier was trained on this footage.

- **Every frame** analyzes every decodable image in order, using video time. This is the repeatable comparison for changing rules.
- **Real time** paces the video through the threaded camera observer, including its bounded queue, stale-frame checks, tracking loss and action callbacks. Late frames can drop. The [results viewer](../desktop/results.html) shows frames processed and each action time for both runs. A tracked frame means the recognizer accepted the geometry, including neutral poses. An action in the viewer is a proposed input. No desktop events were executed.
- Each clip starts with fresh tracking and gesture state. All seven gestures were enabled, mirroring was on and one-finger scrolling was off. The guarded runs changed only the fist requirement. We used Apple M5 Max, Python 3.11, MediaPipe 0.10.35, OpenCV 4.11 and NumPy 1.26. Some batches ran concurrently. The camera watchdog stopped five timed attempts under load. We resumed both swipe batches, the earlier 30 fps benchmark and the earlier locked signing test from verified checkpoints, retrying incomplete clips. The reports retain real-time frame drops and include all completed clips.
- [Compare replays](../scripts/compare_replays.py) checks the earlier [`4c4ffeb`](https://github.com/PMN123/handsfree-office-v2/commit/4c4ffeb8139aac7f74a02712b7caec1e0d8b1bd6) and updated [`7e582c6`](https://github.com/PMN123/handsfree-office-v2/commit/7e582c6ff40516321e20922cbdff1cd048e4f613) checkpoints. A comparison requires matching hashes of the actual video bytes across both versions and modes, matching settings between versions, the same hand model and runtime, and consistent frame counts offline. The `previous_` columns contain the earlier measurements. The CSV files omit coordinates.

## Instructed swipes

[Simone Porcu, Alessandro Floris and Luigi Atzori’s University of Cagliari dataset](https://zenodo.org/records/16040322) is available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See the [data paper](https://doi.org/10.1016/j.comnet.2022.108781), [movement intervals](https://zenodo.org/records/16040322/files/hand_gesture_timing_stats.csv) and our [source manifest](video/swipes.tsv). The original full-frame AVI files were converted to silent H.264 at 1280 × 720, preserving all 120 frames and 30 fps. Labels were translated to the mirrored view. Classes 1 and 5 move right in the source, left in the studio. Classes 2 and 6 move the other way.

**Scoring.** The [scorer](../scripts/score_swipes.py) inspects the entire four-second clip, including hand arrival, setup and return. A pass requires exactly one action of the expected kind. Its zero-based frame must land between two frames before the annotated start and six after the annotated end, inclusive. Times are rounded to the nearest source frame. A second action always fails, even if one was correct.

| Mirrored command | Correct | Missed | Wrong | Multiple |
| --- | ---: | ---: | ---: | ---: |
| Back, palm left | 33 / 36 | 2 | 0 | 1 |
| Forward, palm right | 34 / 36 | 1 | 1 | 0 |
| Previous tab, two fingers left | 25 / 36 | 2 | 6 | 3 |
| Next tab, two fingers right | 31 / 36 | 1 | 3 | 1 |
| **Total** | **123 / 144** | **6** | **10** | **5** |

The [paired table](video/results.csv) includes timing, expected action and detected commands for both versions. Both gains were Back gestures. One was previously missed and the other went the wrong way. Tab direction remains the largest source of errors.

### Development and reuse

Participants 1–9 provided 108 development labels. The original class 1, user 6, takes 1 and 3 have identical AVI bytes but different intervals (25–44 and 22–43). The default viewer excludes take 3. The revised score is 102 of 107 distinct development recordings, or 103 of 108 labels. Participants 10–21 provided the 144 test recordings.

The first sample used take `((participant + 1) % 3) + 1` for each movement. Earlier results on these people were known. The [historical comparison](video/comparison.csv) recorded a change from 114 to 122 of 144 in the first revision. On the new pair of runs, the earlier detector scored 121. One clip, `c05-u18-t3.mp4`, went from a pass on the original encode to multiple actions on the new encode with **both** detectors.

We verified every source AVI against its pinned digest. The prior two-thread x264 encoding command gave three different decoded hashes in three runs on the same example. With a single thread all three matched. The downloader now uses one thread and keeps receipts for interrupted batches. The published pair uses the same two-thread re-encode per clip on both detectors, with the actual input hashes in the [results](video/results.csv). A fresh encode may give a different score. Reuse one media folder for both runs.

### Frame rate and lighting

The [quality experiment](video/quality.csv) used the first 36 development recordings. Each variant was encoded at 640 × 360 and passed through tracking again. The dim version applies a uniform brightness and contrast reduction. It cannot simulate motion blur, sensor noise or variable exposure.

| Input | One correct action | Missed | Wrong |
| --- | ---: | ---: | ---: |
| 30 fps | 35 / 36 | 1 | 0 |
| 30 fps, dimmed | 34 / 36 | 2 | 0 |
| Every other frame, 15 fps | 25 / 36 | 11 | 0 |

These are matched clips at two rates. The studio warns when observation rate falls below 20 fps. The experiment does not establish a universal cutoff.

## Held poses

The [80 additional clips](video/postures.tsv) come from Cagliari participants 2–21, using the same first-take formula. We had already explored examples from participant 1. These are new recordings from people also present in the swipe experiment. We mapped the [published classes](https://iris.unica.it/retrieve/a7056311-1ffc-449c-a74a-fb286c60f01e/pp2022-comnet_dynamic_hand_gesture_with_cover.pdf) using [the reference figure](https://research.nvidia.com/sites/default/files/pubs/2016-06_Towards-Selecting-Robust/paper.pdf). An OK sign can look like the HandsFree pinch. These are pose labels, with no requested desktop commands.

A match requires at least six consecutive 30 fps source frames of the expected shape within the annotated interval. A dropped frame breaks the run. Both modes processed all 9,600 frames and agreed on all 80 verdicts. The [per-clip results](video/posture-results.csv) include the longest run, total matching frames and all emitted actions. An action can occur outside that interval.

| Shown shape | HandsFree pose | Matched | Observed actions |
| --- | --- | ---: | --- |
| Index finger, class 13 | Index | 20 / 20 | 19 clips scrolled up |
| Two fingers, class 14 | Tab-switch pose | 20 / 20 | None |
| Three fingers, class 15 | Zoom pose | 20 / 20 | None |
| OK sign, class 25 | Pinch | 18 / 20 | 18 clicks across 18 clips |

The two- and three-finger examples illustrate why shape and movement need separate checks. Holding the shape should leave tabs and zoom alone. A real three-finger vertical zoom and a complete app-switch selection still need dedicated labeled recordings. Their state transitions are covered by [synthetic tests](../tests/test_gestures.py).

## Unintended commands

The 30 everyday clips cover ten typing examples, two keyboard or mouse shots, seven pointing clips, three finger snaps, six touchscreen interactions, cube solving and handwashing. Examples include [Prompt-to-Gesture](https://huggingface.co/datasets/sano90/prompt-to-gesture), [typing clips](https://huggingface.co/datasets/andrewt28/keystroke-typing-videos) and Wikimedia Commons. The [source list](video/observations.tsv) includes authors, links, license notes, conversions and digests.

| Same activities | Clips with actions | Total actions |
| --- | ---: | ---: |
| First prototype | 7 / 30 | 42 |
| Earlier detector | 2 / 30 | 3 |
| Current, default controls | 0 / 30 | 0 |
| Current, require a fist | 0 / 30 | 0 |

The earlier detector sent two Forward commands during [hunt-and-peck typing](https://commons.wikimedia.org/wiki/File:Hunt_and_peck_typing_%E2%80%94_Monkeytype_benchmark.webm) and one Back command while [solving a cube](https://commons.wikimedia.org/wiki/File:Solving_Rubiks_Cube.webm). The new wrist and fingertip check suppressed all three. The real-time default run processed 15,672 of 15,685 frames. Seven clips contained no accepted hand pose. See the [default results](video/results.csv), [fist-lock results](video/guard.csv) and [historical comparison](video/everyday-comparison.csv).

Fist lock requires a steady tucked fist for 0.65 seconds. The user has five seconds to start one action. Moving out of view locks it. A scroll hold can repeat in one direction during that window. The app switcher remains active through selection, cancellation or its own timeout. This option is a deliberate extra gesture. A person signing or counting may also form a fist.

**Counterexample.** The full [Ghanaian manual alphabet recording](https://commons.wikimedia.org/wiki/File:Alphabets_-_Ghanaian_Sign_Language.webm) produced one click at 15.767 seconds and two scroll steps at 32.867 and 38.833 seconds on a separate frame-by-frame run with fist lock. The Dutch hand alphabet and two counting examples stayed quiet in that [four-recording check](video/guard-challenge.csv). These extra offline trials are separate from the 1,992 paired rows. Turn off tracking when doing other things. Never treat this control as authentication or a guarantee against unintended input.

The 44 exploratory clips have no command labels. Both versions issued 112 actions across 11 of them. Two demos from GIF sources were re-encoded with one thread using the same cropping or padding. Their input hashes are in [results.csv](video/results.csv).

### Signing as a separate control

All 174 original videos depict communication. Any command counts as unintended. The [source and selection notes](video/signs/README.md) document 109 Costa Rican signs, 60 Mexican dynamic letters and five Arabic word clips, including eight corrupt files excluded before testing. No signing examples from this collection informed the gesture rules.

| [Unintended inputs](video/signs.csv) | Earlier | Current |
| --- | ---: | ---: |
| Clips with any action | 36 / 174 | 35 / 174 |
| Clips with a history or tab command | 5 / 174 | 4 / 174 |
| Total commands | 63 | 62 |
| Scroll steps | 58 | 58 |
| [Clips with any action after enabling fist lock](video/signs-guarded.csv) | 0 / 174 | 0 / 174 |

The current detector fired on 17 of the 109 Costa Rican clips and 18 of the 60 Mexican clips. All five Arabic clips stayed quiet. Source-speed playback processed 11,426 of 11,435 frames with defaults and 11,434 with fist lock. Fist lock starts closed on every clip. A longer conversation may contain a valid unlock sequence, as in the Ghanaian example above.

### First-person swipes

The [BiCE-HG subset](video/bice/README.md) contains 46 unmodified 4K videos from 23 participants. The camera sees the back of an open hand. The archive description and the raw image directions differ. We checked the frames before scoring and labeled all 46 as moving right **after** mirroring. A pass requires one Forward command and no other action.

The [results](video/bice-results.csv) improved from 18 to 21 of 23 in full light while seated and from 15 to 18 of 23 in low light while standing. There were no lost passes, wrong commands or extra actions. All 3,062 frames were processed in real time. These recordings test one direction from a different camera position. Lighting and posture changed together.

## Independent source of short sequences

The [Gesture Recognition dataset](https://github.com/imsparsh/Gesture-Recognition-Dataset) from [imsparsh on Kaggle](https://www.kaggle.com/datasets/imsparsh/gesture-recognition) supplies 663 training and 100 validation sequences of 30 ordered PNGs. See the [license supplied with the archive](video/imsparsh-LICENSE.txt) and [source manifest](video/sequences.tsv). We remuxed the original PNG packets losslessly. The dataset did not provide a verified capture rate or movement intervals. We assumed 15 fps and replayed the same 100 validation examples and 299 benchmark examples at 30 fps as a sensitivity check.

After checking the mirrored directions on development examples, we expected Back for left and Forward for right. A swipe needs exactly one correct action anywhere in the sequence. Stop, thumbs up and thumbs down should be quiet. A stationary open-palm stop is especially challenging because it can resemble a control pose. Only directions and event counts are scored here.

| Replayed group | Earlier correct | Current correct | Quiet in both |
| --- | ---: | ---: | ---: |
| First 64 training sequences | 21 / 27 | 25 / 27 | 37 / 37 |
| 180 further development examples | 41 / 80 | 62 / 80 | 100 / 100 |
| Earlier 120-sequence check | 12 / 42 | 32 / 42 | 77 / 78 |
| Validation, 15 fps | 19 / 41 | 34 / 41 | 59 / 59 |
| Same validation, 30 fps | 18 / 41 | 34 / 41 | 59 / 59 |
| **299 benchmark sequences, 15 fps** | **54 / 124** | **105 / 124** | **174 / 175** |
| [Same benchmark at 30 fps](video/speed-results.csv) | 60 / 124 | 100 / 124 | 174 / 175 |

The splits use source order, without verified person identities. We sorted training folders, took the first 64 and last 120, then selected the first 60 remaining from each of three dates for development. The remaining 299 were initially reserved for the earlier detector. All 763 sequence digests differ. One PNG was shared between two stop examples (`extra/train-024-stop.mkv` and `final/train-058-stop.mkv`). There were no matching PNG packets between training and validation.

### What changed on the 124 swipes

At 15 fps, 53 of 65 left swipes passed, up from 26. Right swipes rose from 28 to 52 of 59. The only control with commands was `train-077-stop.mkv` at both speeds. The 30 fps replay issued one scroll on that clip with each detector. We do not know the original speed.

The [diagnostics](video/sequence-results.csv) describe the recorded palm path, independently of the action decision. Of the 19 remaining misses, 11 lacked even five consecutive open or edge-on frames. Three had no hand landmarks at any point. The next useful experiment is to improve hand acquisition during blur and near the edges, using new examples before changing how gestures are accepted.

| Movement in the expected direction | 70 earlier misses | 19 current misses | 105 current passes |
| --- | ---: | ---: | ---: |
| Five consecutive open or edge-on palm frames | 58 | 8 | 104 |
| Continuous travel of at least 30% of the view | 28 | 1 | 77 |
| Also reached the target outer third | 9 | 0 | 55 |
| Also showed an open palm there | 7 | 0 | 53 |

The [report script](../scripts/report_videos.py) averages the wrist and four finger bases after mirroring. It measures continuous travel over 0.25 to 1.3 seconds with at least five open or edge-on frames. A missing hand or different pose breaks this diagnostic run. The actual detector also accepts shorter movements after a pause and can combine confirmed palms with image motion.

In **Gestures → Browser history**, a gold dot marks the palm's actual horizontal position. For a wide sweep, keep the wrist and fingertips in view while moving into the solid section. For a shorter swipe, pause with the palm open before starting. The position guide never triggers commands.

![The studio showing the actual palm position below the enlarged hand](images/sweep.png)

## Try it locally

Use the [desktop setup](SETUP.md#start-the-desktop). The following examples use a POSIX shell from the project root. Use a fresh output folder for a new experiment. No webcam or phone is needed.

```sh
P=.handsfree/bin/python
OUT="$(mktemp -d)"
"$P" server/server.py --mock-camera desktop/swipes.mp4 --open-panel
```

Choose **Play recording** in the browser. Stop the server with Ctrl+C before starting another one. Use `desktop/guard.mp4 --require-fist` for the locked demonstration. The CLI accepts local MP4, MOV, M4V, MKV, WebM, AVI, GIF and OGV recordings supported by your decoder. Replay refuses Live input. Once tracking has started, a gap of more than 1.25 seconds without a fresh frame stops the camera. If the terminal reports a stall, close other heavy jobs and try again. Omit `--realtime` to check the same video without the playback deadline.

```sh
"$P" scripts/replay_gestures.py --realtime desktop/swipes.mp4 desktop/demo.mp4
"$P" scripts/replay_gestures.py --realtime --require-fist desktop/guard.mp4
"$P" scripts/replay_gestures.py --json "$OUT/my-run.json" --pose-log --realtime --resume "/path/to/my-clip.mp4"
```

For long runs, `--resume` writes one verified checkpoint per finished clip under `<report>.json.parts/`. If a clip fails or you stop early, repeat the same command. A completed report is never overwritten in this mode. Use a new report name for a fresh run. Checks include recording bytes, settings, Python and package versions, system, recognizer, adapter and model hashes. Keep these folders private. Reports contain filenames, pose counts and events. Optional `--pose-log` includes pose names and times. `--trace` additionally stores landmark trajectories offline. Neither option records audio or image files. The published CSVs contain no joint trajectories.

### Reproduce the 54 to 105 comparison

Use a Git checkout with the two commits above, a completed desktop setup, Bash and the [Gesture Recognition archive](https://www.kaggle.com/datasets/imsparsh/gesture-recognition). The following commands start with a fresh directory. Each detector receives the **same MKV files**. Allow about 25 minutes when running sequentially on comparable hardware.

```bash
P=.handsfree/bin/python
OUT="$(mktemp -d)"
ZIP="$HOME/Downloads/gesture-recognition.zip"
"$P" scripts/prepare_sequences.py "$ZIP" "$OUT/final" --sample final --fps 15
for revision in before after
do
  sha=4c4ffeb
  if [ "$revision" = after ]; then sha=7e582c6; fi
  root="$OUT/$revision"
  mkdir -p "$root"
  git archive "$sha" server scripts | tar -xf - -C "$root"
  mkdir -p "$root/server/models"
  cp server/models/hand_landmarker.task "$root/server/models/"
  "$P" "$root/scripts/replay_gestures.py" --resume --trace \
    --json "$root/final-trace.json" "$OUT"/final/*.mkv || break
  "$P" "$root/scripts/replay_gestures.py" --resume --realtime \
    --json "$root/final-realtime.json" "$OUT"/final/*.mkv || break
done
cp -R desktop "$OUT/paired"
"$P" scripts/compare_replays.py "$OUT/before" "$OUT/after" --only final --check --out "$OUT/paired"
```

Open `$OUT/paired/results.html`. The [comparison script](../scripts/compare_replays.py) counts gains and losses separately and flags extra commands on individual controls, including repeated commands on a clip that was already noisy. It also flags changes between failed swipe attempts for review. A completed comparison keeps failures in the report even when `--check` returns a nonzero status. Keep the `.json.parts` folders for verification. The trace files contain hand coordinates and should stay local.

For the 30 fps test, use the same `--sample final` with `--fps 30` and replace the folder, filename prefix and `--only` value with `speed`. Keep the 15 fps files separate.

<details>
<summary>Reproduce the 95-swipe check without image motion</summary>

Use the current checkout. This runs the landmark model again, omitting the optional pixel measurement. It never sends input to the desktop.

```bash
"$P" - "$OUT/final" <<'PY'
from collections import Counter
from pathlib import Path
import sys

sys.path[:0] = ["server", "scripts"]
from playback import frames
from recognizer import GestureRecognizer
from report_videos import measure, sequence_labels

counts = Counter()
for name, row in sequence_labels("final").items():
    detector = GestureRecognizer()
    events = []
    for t, points, aspect in frames(Path(sys.argv[1]) / name):
        actions = detector.update(points, t, aspect_ratio=aspect)
        events.extend((t, a) for a in actions)
    events.extend((t, a) for a in detector.reset())
    result = measure({"events": events, "frames": 30, "poses": {}}, row)
    counts[result["verdict"]] += 1
print(counts)
PY
```

</details>

### Additional challenges

From the project root, the following commands fetch the [signing videos](video/signs/README.md) and [first-person swipes](video/bice/README.md) into the same scratch area. Both downloaders accept `--verify` for offline verification. The signing archives require bsdtar with RAR5 support.

```bash
"$P" scripts/fetch_signs.py "$OUT/signs"
"$P" scripts/fetch_bice.py "$OUT/bice"
for revision in before after
do
  root="$OUT/$revision"
  for group in fresh signlock wearable
  do
    files=("$OUT"/signs/*.mp4)
    flags=()
    if [ "$group" = signlock ]; then flags+=(--require-fist); fi
    if [ "$group" = wearable ]; then files=("$OUT"/bice/*.mp4); fi
    "$P" "$root/scripts/replay_gestures.py" --resume "${flags[@]}" \
      --json "$root/$group-trace.json" "${files[@]}" || break 2
    "$P" "$root/scripts/replay_gestures.py" --resume --realtime "${flags[@]}" \
      --json "$root/$group-realtime.json" "${files[@]}" || break 2
  done
done
"$P" scripts/compare_replays.py "$OUT/before" "$OUT/after" --only final fresh signlock wearable --check --out "$OUT/paired"
```

For the full paired dashboard, follow the same naming convention for `swipes`, `postures`, `everyday`, `mixed` and `guard`, the six sequence groups below, and `speed`. Use `--pose-log` for held poses, `--require-fist` for `guard` and the 30 everyday clips for both `everyday` and `guard`. The `-trace.json` suffix denotes offline measurement. Only the sequence groups need the optional `--trace` flag. Omit `--only` to verify all groups together.

### Reproduce the Cagliari tests

Install curl, FFprobe and FFmpeg with libx264. The [downloader](../scripts/fetch_swipes.py) uses HTTPS ranges, verifies source members, transcodes them and checks every packet timestamp. The default four-clip download is enough for a quick trial. Start with an empty folder. Local FFmpeg versions can produce different compressed bytes. Keep the generated `INDEX.tsv`.

```sh
"$P" scripts/fetch_swipes.py "$OUT/demo"
"$P" scripts/fetch_swipes.py "$OUT/demo" --verify
"$P" scripts/replay_gestures.py --realtime --resume --json "$OUT/demo.json" "$OUT"/demo/*.mp4
"$P" scripts/score_swipes.py "$OUT/demo/INDEX.tsv" "$OUT/demo.json"
```

The full swipe test requests about 3.4 GB from the source ZIP. The 80 pose clips are a separate download. These commands keep the raw inputs outside the repository.

```sh
"$P" scripts/fetch_swipes.py "$OUT/swipes" --sample all
"$P" scripts/fetch_swipes.py "$OUT/swipes" --sample all --verify
"$P" scripts/replay_gestures.py --resume --json "$OUT/swipes-offline.json" "$OUT"/swipes/*.mp4
"$P" scripts/replay_gestures.py --resume --realtime --json "$OUT/swipes-realtime.json" "$OUT"/swipes/*.mp4
"$P" scripts/score_swipes.py "$OUT/swipes/INDEX.tsv" "$OUT/swipes-realtime.json" --split all --csv "$OUT/swipes.csv"
"$P" scripts/check_video_quality.py "$OUT/swipes" "$OUT/quality.csv"

"$P" scripts/fetch_swipes.py "$OUT/poses" --sample postures
"$P" scripts/replay_gestures.py --resume --pose-log --json "$OUT/poses-offline.json" "$OUT"/poses/*.mp4
"$P" scripts/replay_gestures.py --resume --pose-log --realtime --json "$OUT/poses-realtime.json" "$OUT"/poses/*.mp4
```

The swipe scorer prints all labels, including the known duplicate. The browser excludes that label by default.

Create a dashboard from those two sets. The HTML, scripts and stylesheet are static. Work in a copy to keep the original published results intact.

```sh
cp -R desktop "$OUT/viewer"
"$P" scripts/report_videos.py --swipes-only \
  --offline "$OUT/swipes-offline.json" --camera "$OUT/swipes-realtime.json" \
  --postures-offline "$OUT/poses-offline.json" --postures-camera "$OUT/poses-realtime.json" \
  --out "$OUT/viewer"
```

Open `$OUT/viewer/results.html`. For the full report omit `--swipes-only` and include reports for all 74 [additional clips](video/observations.tsv) in the corresponding `--offline` and `--camera` lists. Use the original names in that manifest. The two cropped or re-encoded examples have specific processing notes. Supply `--guard-offline` and `--guard-camera` with the 30 everyday examples run again using `--require-fist`. Consult the linked source terms before fetching any examples. Most source footage is intentionally excluded from the project.

### Reproduce the short sequences

Download the [Gesture Recognition ZIP](https://www.kaggle.com/datasets/imsparsh/gesture-recognition) locally. This loop requires Bash, FFmpeg and the complete source archive. Change `ZIP` to the local filename. Only the validation set runs at two speeds.

```bash
ZIP="$HOME/Downloads/gesture-recognition.zip"
for stem in slow fast training check extra final
do
  sample="$stem"
  fps=15
  case "$stem" in
    slow) sample=validation ;;
    fast) sample=validation; fps=30 ;;
    training) sample=dev ;;
  esac
  "$P" scripts/prepare_sequences.py "$ZIP" "$OUT/$stem" --sample "$sample" --fps "$fps" || break
  "$P" scripts/replay_gestures.py --resume --trace --json "$OUT/$stem-trace.json" "$OUT/$stem"/*.mkv || break
  "$P" scripts/replay_gestures.py --resume --realtime --json "$OUT/$stem-realtime.json" "$OUT/$stem"/*.mkv || break
done
```

Add `--sequences "$OUT"` to the dashboard command. The `-trace.json` suffix identifies the offline runs for the importer. Omit `--trace` to store no landmark trajectories and skip the optional palm measurements. The dashboard stores only aggregate movement measurements for each clip. Use the split and filename together because ordinals restart in each group.

## Bundled media and attribution

The browser reads synchronized overlays measured offline. `scripts/build_replay.py` regenerates those overlays from the bundled silent MP4 files. It never synthesizes a successful action. The [replay checks](../tests/test_video.py) verify the media hashes and expected actions. The model and recognizer can also be run again through both paths with `HANDSFREE_VIDEO_TESTS=1`.

- [Swipes](../desktop/swipes.mp4) contains four Cagliari development excerpts, classes 1, 2, 5 and 6, user 1, take 3. Each uses source frames 9–83, inclusive, at 30 fps. We resized to 960 × 540, concatenated the clips and mirrored the view for playback. Credit Simone Porcu, Alessandro Floris and Luigi Atzori, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), [source](https://zenodo.org/records/16040322).
- [Holds & pinch](../desktop/demo.mp4) uses zero-based frames 156–203, 453–500, 603–662 and 1206–1343 from [Alphabets – Ghanaian Sign Language](https://commons.wikimedia.org/wiki/File:Alphabets_-_Ghanaian_Sign_Language.webm) by Uprising Man, [CC0](https://creativecommons.org/publicdomain/zero/1.0/). We combined and resized the excerpts to 960 × 540 at 30 fps. The detector emitted three up-scrolls, one click and five down-scrolls.
- [Fist lock](../desktop/guard.mp4) uses one continuous excerpt from the same CC0 source, frames 375–554, at 1280 × 720 and 30 fps. A tucked fist was followed by a click at frame 98. The later index pose did not scroll. A smaller 960-pixel-wide trial lost that click on an ARM test host. The chosen demo illustrates the feature and is sensitive to input quality.
