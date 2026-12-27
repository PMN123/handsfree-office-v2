# HandsFree recorded-camera evaluation

[Watch three clips](../desktop/replay.html) · [Inspect results](../desktop/results.html) · [Run your own clip](#try-it-locally)

**What to try first.** In Preview, choose one gesture and practice at 30 fps with your wrist and fingertips in view. For browser history, pause briefly with an open palm before moving left or right. Finish a wide sweep toward the edge. For Live use, consider **Require a fist before each action** and enable only the gestures you need. Stop tracking when you are done.

## Results at a glance

These measurements come from the December 27, 2026 run on an Apple silicon Mac. Both phone apps use this desktop detector. The phone’s own camera was never involved.

| Test | What counted | Real-time result |
| --- | --- | --- |
| 12 people, three takes of four instructed swipes | One correctly timed action, correct direction, no extras | **122 of 144** |
| 20 people, one take of each of four hand shapes | Requested shape seen for six consecutive source frames | **78 of 80** |
| Everyday activity, about ten minutes | Clips with no actions | **28 of 30** with defaults, **30 of 30** with fist lock |
| 299 reserved image sequences at an assumed 15 fps | Swipes with one correct action, other poses with none | **54 of 124** swipes, **174 of 175** other poses |
| Signing, counting, vertical motions and other examples | Observation only | 11 of 44 emitted at least one action |

The input pool contains 405 distinct video sources plus 763 distinct 30-image sequences. The same source can have more than one annotation, speed or configuration. The short bundled demos are excerpts. None of these repeats add to the source counts. The different tasks have different success criteria. Combining them into a single accuracy figure would be misleading.

Including repeats for configuration and timing tests, all **1,299 rows** had the same verdict in both modes. The mock camera processed **108,005 of 108,054 frames**. Matching verdicts can include matching failures and do not require identical timestamps.

[![The local video dashboard shows swipe results and a list of individual trials](images/results.png)](../desktop/results.html)

### How the mock camera works

[OpenCV and MediaPipe](../server/gestures.py) decode a local video frame, mirror it, convert it to RGB and locate 21 landmarks on one hand. [Playback](../server/playback.py) uses presentation timestamps and falls back to the nominal rate if they stall. The [recognizer](../server/recognizer.py) accounts for aspect ratio, uses palm-relative distances and checks pose stability, direction, time and release. No classifier was trained on this footage.

- **Every frame** analyzes every decodable image in order, using video time. This is the repeatable comparison for changing rules.
- **Real time** paces the video through the threaded camera observer, including its bounded queue, stale-frame checks, tracking loss and action callbacks. Late frames can drop. The [results viewer](../desktop/results.html) shows frames processed and each action time for both runs. A tracked frame means the recognizer accepted the geometry, including neutral poses. An action in the viewer is a proposed input. No desktop events were executed.
- Each clip starts with fresh tracking and gesture state. All seven gestures were enabled, mirroring was on and one-finger scrolling was off. The guarded comparison changed only the fist requirement. Apple M5 Max, Python 3.11, MediaPipe 0.10.35, OpenCV 4.11 and NumPy 1.26 were used. Different builds, video encoders and system load can change detections. Some jobs ran concurrently. One development run and two runs of the 180-example group stopped at the camera watchdog. We reran the group, using saved checkpoints to resume the last run. The tables use fully completed runs of the final detector.

## Instructed swipes

[Simone Porcu, Alessandro Floris and Luigi Atzori’s University of Cagliari dataset](https://zenodo.org/records/16040322) is available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See the [data paper](https://doi.org/10.1016/j.comnet.2022.108781), [movement intervals](https://zenodo.org/records/16040322/files/hand_gesture_timing_stats.csv) and our [source manifest](video/swipes.tsv). The original full-frame AVI files were converted to silent H.264 at 1280 × 720, preserving all 120 frames and 30 fps. Labels were translated to the mirrored view. Classes 1 and 5 move right in the source, left in the studio. Classes 2 and 6 move the other way.

**Scoring.** The [scorer](../scripts/score_swipes.py) inspects the entire four-second clip, including hand arrival, setup and return. A pass requires exactly one action of the expected kind. Its zero-based frame must land between two frames before the annotated start and six after the annotated end, inclusive. Times are rounded to the nearest source frame. A second action always fails, even if one was correct.

| Mirrored command | Correct | Missed | Wrong | Multiple |
| --- | ---: | ---: | ---: | ---: |
| Back, palm left | 31 / 36 | 3 | 1 | 1 |
| Forward, palm right | 34 / 36 | 1 | 1 | 0 |
| Previous tab, two fingers left | 26 / 36 | 2 | 6 | 2 |
| Next tab, two fingers right | 31 / 36 | 1 | 3 | 1 |
| **Total** | **122 / 144** | **7** | **11** | **4** |

The real-time run processed 17,279 of 17,280 frames. Its command timestamps agreed with the every-frame run across all 144 clips. Tab direction is the largest source of errors. The test uses controlled, instructed movements. It cannot predict daily desk performance.

### Development and reuse

Participants 1–9 provided 108 development labels. The original class 1, user 6, takes 1 and 3 have identical AVI bytes but different intervals (25–44 and 22–43). The default viewer excludes take 3. The revised score is 102 of 107 distinct development recordings, or 103 of 108 labels. Participants 10–21 provided the 144 test recordings.

The first sample used take `((participant + 1) % 3) + 1` for each movement. We saw the first 48 test results during development. The first revision used additional development examples and handled wrist pivots and preparation movements. Its settings were fixed before scoring the other 96 test recordings. That revision passed 40 of the original 48 and 82 of the additional 96. Later the 144 served as regression tests, including a fix for a wide sweep firing while moving into position.

The [paired comparison](video/comparison.csv) records the earlier prototype and revised actions on the same frames. The earlier prototype dates to this revamp. It passed 114 of 144. Ten previously failing clips passed and two previously passing clips regressed. The current detector reproduced the revised events on all 252 label rows in the every-frame run.

### Frame rate and lighting

The [quality experiment](video/quality.csv) used the first 36 development recordings. Each variant was encoded at 640 × 360 and passed through tracking again. The dim version applies a uniform brightness and contrast reduction. It cannot simulate motion blur, sensor noise or variable exposure.

| Input | One correct action | Missed | Wrong |
| --- | ---: | ---: | ---: |
| 30 fps | 35 / 36 | 1 | 0 |
| 30 fps, dimmed | 34 / 36 | 2 | 0 |
| Every other frame, 15 fps | 22 / 36 | 13 | 1 |

These are matched clips at two rates. The studio warns when observation rate falls below 20 fps. The experiment does not establish a universal cutoff.

## Held poses

The [80 additional clips](video/postures.tsv) come from Cagliari participants 2–21, using the same first-take formula. We had already explored examples from participant 1. These are new recordings from people also present in the swipe experiment. We mapped the [published classes](https://iris.unica.it/retrieve/a7056311-1ffc-449c-a74a-fb286c60f01e/pp2022-comnet_dynamic_hand_gesture_with_cover.pdf) using [the reference figure](https://research.nvidia.com/sites/default/files/pubs/2016-06_Towards-Selecting-Robust/paper.pdf). An OK sign can look like the HandsFree pinch. These are pose labels, with no requested desktop commands.

A match requires at least six consecutive 30 fps source frames of the expected shape within the annotated interval. A dropped frame breaks the run. Both modes agreed on the verdicts. Real time processed 9,588 of 9,600 frames. The [per-clip results](video/posture-results.csv) include the longest run, total matching frames and all emitted actions. An action can occur outside that interval.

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
| Before the final hold checks | 7 / 30 | 42 |
| Revised, default controls | 2 / 30 | 3 |
| Revised, require a fist | 0 / 30 | 0 |

Counts agreed in real time and frame by frame. The [per-recording comparison](video/everyday-comparison.csv) lists frame totals and each action with its time in seconds for all three settings. The real-time default run dropped 35 of 15,685 frames. Fist lock processed all 15,685. Seven clips had no usable hand frames, so quiet clips alone are weak evidence. These examples informed the changes and do not measure a general false-positive rate.

The revised detector ignores tiny scroll and pinch poses, checks thumb separation before interpreting a raised index and requires the extended middle finger to stay steady during a click. That removed 36 scroll steps during pointing, two during a snap and one click while typing. Two **Forward** events remained in [hunt-and-peck typing](https://commons.wikimedia.org/wiki/File:Hunt_and_peck_typing_%E2%80%94_Monkeytype_benchmark.webm) and one **Back** event occurred during [cube solving](https://commons.wikimedia.org/wiki/File:Solving_Rubiks_Cube.webm). See [default results](video/results.csv) and [fist-lock results](video/guard.csv).

Fist lock requires a steady tucked fist for 0.65 seconds. The user has five seconds to start one action. Moving out of view locks it. A scroll hold can repeat in one direction during that window. The app switcher remains active through selection, cancellation or its own timeout. This option is a deliberate extra gesture. A person signing or counting may also form a fist.

**Counterexample.** The full [Ghanaian manual alphabet recording](https://commons.wikimedia.org/wiki/File:Alphabets_-_Ghanaian_Sign_Language.webm) produced one click at 15.767 seconds and two scroll steps at 32.867 and 38.833 seconds on a separate frame-by-frame run with fist lock. The Dutch hand alphabet and two counting examples stayed quiet in that [four-recording check](video/guard-challenge.csv). These extra offline trials are separate from the 1,299 paired rows. Turn off tracking when doing other things. Never treat this control as authentication or a guarantee against unintended input.

Among the 44 exploratory clips, 11 emitted actions. A [two-finger example](https://gibranbenitez.github.io/IPN_Hand/Classes) produced Previous tab. Two counting clips opened and canceled the app switcher. The four vertical swipes did not zoom. Some natural signing produced scrolling and clicks. HandsFree recognizes control patterns and does not translate signs.

## Independent source of short sequences

The [Gesture Recognition dataset](https://github.com/imsparsh/Gesture-Recognition-Dataset) from [imsparsh on Kaggle](https://www.kaggle.com/datasets/imsparsh/gesture-recognition) supplies 663 training and 100 validation sequences of 30 ordered PNGs. See the [license supplied with the archive](video/imsparsh-LICENSE.txt) and [source manifest](video/sequences.tsv). We remuxed the original PNG packets losslessly. The dataset did not provide a verified capture rate or movement intervals. We assumed 15 fps and replayed the same 100 validation examples at 30 fps as a sensitivity check.

After checking the mirrored directions on development examples, we expected Back for left and Forward for right. A swipe needs exactly one correct action anywhere in the sequence. Stop, thumbs up and thumbs down should be quiet. A stationary open-palm stop is especially challenging because it can resemble a control pose. Only directions and event counts are scored here.

| Set | Correct swipes | Quiet controls |
| --- | ---: | ---: |
| First 64 training sequences | 21 / 27 | 37 / 37 |
| 180 further development examples | 41 / 80 | 100 / 100 |
| Earlier 120-sequence check | 12 / 42 | 77 / 78 |
| Validation, 15 fps | 19 / 41 | 59 / 59 |
| Same validation examples, 30 fps | 18 / 41 | 59 / 59 |
| **299 sequences reserved for the final detector** | **54 / 124** | **174 / 175** |

These splits use source order, not verified person identities. We sorted training folders, took the first 64 and last 120, then selected the first 60 remaining from each of three dates for development. The remaining 299 were first processed after freezing this detector. All 763 sequence hashes were distinct. One PNG payload was shared between the extra development and reserved groups, between two different stop examples (`extra/train-024-stop.mkv` and `final/train-058-stop.mkv`). No full sequence was shared. There were no matching PNG packets between training and validation.

**Where it struggled.** On the reserved swipes, 26 of 65 left and 28 of 59 right passed. All 70 failures were misses. In 58 of these the offline detector saw at least five consecutive open or edge-on palm observations. Future work should measure motion and tracking continuity before loosening the gesture rules. One stop example (`train-077-stop.mkv`) triggered three up-scrolls. The [sequence results](video/sequence-results.csv) record each failure separately. Do not pool the two validation speeds or reuse this test as an untouched holdout after further tuning.

### What happened during the missed sweeps

The [interactive results](../desktop/results.html) show a palm movement summary when you select an individual swipe from the short sequences. The table below compares the 70 missed swipes with the 54 successes. It uses the same reserved examples. These diagnostics were added after scoring, with no change to the commands or verdicts.

| Movement observed in the expected direction | Of 70 misses | Of 54 passes |
| --- | ---: | ---: |
| At least five consecutive open or edge-on palm frames | 58 | 54 |
| Moved at least 30% of the frame width in one continuous sweep | 28 | 50 |
| Also reached the target outer third in that sweep | 9 | 46 |
| Also showed an open palm there | 7 | 46 |

We used the mean horizontal coordinate of the wrist and four finger bases, after mirroring. The [report script](../scripts/report_videos.py) compares travel anywhere in the clip with travel over 0.25 to 1.3 seconds during a continuous run of at least five open or edge-on frames. A different pose or a missing hand breaks the run. The diagnostic cannot determine whether motion stopped, a finger curled or tracking failed. The live rules also check size, level travel, preparation and direction changes, tolerate some neutral frames and support a separate short swipe after a pause. A single miss can involve several of these factors.

In **Gestures → Browser history**, a gold dot marks the palm's actual horizontal position. For a wide sweep, keep the wrist and fingertips in view while moving into the solid section. For a shorter swipe, pause with the palm open before starting. The position guide never triggers commands.

![The studio showing the actual palm position below the enlarged hand](images/sweep.png)

## Try it locally

Use the [desktop setup](../README.md#start-the-desktop). The following examples use a POSIX shell from the project root. Use a fresh output folder for a new experiment. No webcam or phone is needed.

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
