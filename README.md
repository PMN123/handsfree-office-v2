# HandsFree

Control a computer with tilt, voice and hand gestures. Use an iPhone or Android phone as a remote, or practice gestures on the computer without a phone. Both apps use the same desktop server.

[Android](android/README.md) · [iPhone](ios/README.md) · [Compatibility and next steps](docs/COMPATIBILITY.md) · [Recorded video tests](docs/VIDEO_TESTS.md) · [Protocol](PROTOCOL.md)

[![HandsFree showing a two-finger flick, its landmarks, path and detected tab switch](docs/images/swipes.png)](desktop/replay.html)

## Try it without a webcam

Open [desktop/replay.html](desktop/replay.html) in a browser from a local copy of the project. Choose **Holds & pinch**, **Swipes** or **Fist lock**. Select a moment, slow playback to ¼ speed or move frame by frame with the slider and arrow keys. The overlays show actual measurements saved from the desktop recognizer. No installation, network or desktop control is involved.

The [same 124 swipes](docs/VIDEO_TESTS.md) now produce **105 correct commands, up from 54** at an assumed 15 fps. The same 174 of 175 stop and thumb gestures stayed quiet. In the local [results viewer](desktop/results.html), choose **51 recovered** to see the saved actions and timing for both versions. These are recorded tests on a previously used benchmark.

To run the recognizer again on your Mac, double-click [TryRecording.command](TryRecording.command), then choose **Play recording**. This runs the video through the same tracker, gesture state machine and action callbacks as a webcam. The first run installs the desktop dependencies. Run `./TryRecording.command --guard` for the fist-and-pinch example. To test a local clip, run `./TryRecording.command "/path/to/your video.mp4"`. You can put `--guard` before the filename.

### Try the native phone apps on a Mac

Double-click [TryPhone.command](TryPhone.command) and choose Android or iPhone. This opens a temporary phone and the studio in local Preview with the swipe recording. Use `10.0.2.2` on Android or `127.0.0.1` on iPhone. Open **Phone** in the studio to pair, then tap **Enable** beside **Hand gestures** on the phone. Expect Back, Forward, Previous tab and Next tab. Press Ctrl+C in the terminal to close the server and remove the temporary device.

For [prerequisites and other clips](docs/COMPATIBILITY.md#start-a-development-session), see the compatibility guide. The command-line equivalents are `./TryPhone.command android` and `./TryPhone.command iphone`. The recording stays on the Mac and both apps use the same recognizer.

## Start the desktop

Use Python 3.11 with a supported desktop. Run commands from the project root. Setup creates `.handsfree` and checks the model against a pinned SHA-256 digest. An internet connection is needed for the first install. Do not use the legacy `venv` folders. On macOS, double-click [HandsFree.command](HandsFree.command) for setup and Preview on trusted private Wi-Fi.

**macOS or X11 Linux**

```sh
./setup.sh
.handsfree/bin/python server/server.py --lan --open-panel
```

**Windows PowerShell**

```powershell
.\setup.ps1
.\.handsfree\Scripts\python.exe server\server.py --lan --open-panel
```

The studio runs at [127.0.0.1 on port 8766](http://127.0.0.1:8766/). Omit `--lan` for local-only practice or a simulator. For a lighter install without a camera or replay engine, run `./setup.sh --core` or `.\setup.ps1 -Core`. See the [host requirements and test coverage](docs/COMPATIBILITY.md) before using Linux or Windows.

## Pair a phone

1. On a trusted private network, open **Phone** in the studio. Use **Show** to reveal the six-digit code.
2. Install the [Android app](android/README.md) or run the [iPhone project](ios/README.md) in Xcode. Enter the computer’s private IPv4 address and the full code, including leading zeroes. Stop any desktop practice first. Only one phone can pair at a time.
3. Select **Connect**. Grant Local Network or Nearby devices access if asked. Compare all four **Computer ID** groups on your phone with the studio. Confirm only an exact match. If they differ, cancel. You can expand the full SHA-256 fingerprint on both screens.
4. Check **Preview** on the phone. Try **Click**, then **Start motion**. Recenter in portrait with the screen up. Lower the right edge to move right or the top edge to move down. Check the virtual pointer and activity list in **Phone**.
5. Try **Listen** and say “new tab,” “next slide,” “scroll down” or “type hello team.” Each Listen sends at most one command. **Hand gestures** uses the computer camera. A server started with `--mock-camera` shows **Video replay** instead.
6. **Stop all** keeps the phone paired and waits for the computer to acknowledge the stop. **End session** on the computer closes the connection and replaces the code. Ctrl+C in the server terminal quits.

<p>
  <img src="docs/images/android.png" alt="HandsFree Preview on the Android emulator" width="240">
  <img src="docs/images/iphone.png" alt="HandsFree Preview in the iPhone simulator" width="240">
</p>

## Learn the gestures

Use **Gestures → Customize** before starting tracking to enable only the actions you want. **Clear all** lets you see hand positions without triggering any camera actions. Settings last until the server exits. They apply to practice and to the phone’s camera control. The guide is also available [offline](desktop/index.html).

| Action | How to do it in the mirrored studio |
| --- | --- |
| Switch tabs | Raise your index and middle fingers. Pause, then move left for the previous tab or right for the next one. |
| Scroll up | Hold up your index finger. Relax your hand to stop. |
| Scroll down | Hold up your little finger. Alternatively, turn on **One-finger scrolling**, hold your index finger still to set a center, then move up or down and hold. Return to center between directions. |
| Click | Touch thumb and index fingertips, leaving the other three fingers raised. Hold briefly, then separate the fingertips before clicking again. |
| Zoom | Hold the index, middle and ring fingers up, then move your hand up to zoom in or down to zoom out. |
| Browser history | Raise an open hand with your fingertips above your wrist. Pause, then swipe left to go back or right to go forward. For a wide sweep, watch the gold dot in **Browser history** and finish over one of the solid lines. [See the guide](docs/images/sweep.png). |
| Switch apps | Hold an open palm still for two seconds. Move it sideways to select. Close your hand with your thumb tucked in to choose. Withdraw your hand to cancel. |

Use one hand, keep your wrist and fingertips in view and pause between gestures. Move closer if the studio suggests it. Small hands on screen can still show a pose while scrolling and clicking stay disabled. At 360p, the same 36 development clips produced 35 correct swipes at 30 fps and 22 at 15 fps. Try better lighting and a camera that delivers 30 fps.

To reduce accidental input, choose **Customize → Require a fist before each action**. Tuck your thumb in and hold your fist still for 0.65 seconds. When the studio says **Ready for one gesture**, you have five seconds to start. A scroll hold lasts at most until that window expires. App selection can continue until you choose, cancel or time out. Moving out of view locks the camera again. This option affects only hand gestures.

With default settings, all 30 everyday clips stayed quiet. Signing still triggered commands in 35 of 174 [additional videos](docs/VIDEO_TESTS.md#signing-as-a-separate-control). Fist lock kept those 174 clips quiet, but a separate alphabet recording triggered commands even with it enabled. Start with one gesture, check the active window before using Live and pause tracking when you’re done.

![Gesture studio testing only the pinch gesture](docs/images/studio.png)

## Move from Preview to Live

Preview simulates desktop actions. Camera, microphone and motion sensors are real when enabled. For actual desktop input, quit the preview server and restart with `--live`, then pair again. An example enabling only pinch and tab gestures at startup follows.

```sh
.handsfree/bin/python server/server.py --lan --live --open-panel --only pinch,tabs --require-fist
```

On Windows use the same flags with `.\.handsfree\Scripts\python.exe`. Live camera control requires a paired phone. Video playback is restricted to Preview. Keep **End session** within reach. Avoid testing over sensitive windows.

- Phone traffic uses encrypted WebSockets on port 8765. The app checks the exact certificate you approved before sharing the code. A server restart changes the ID and code. Restart after 24 hours or a network change. Use trusted private Wi-Fi and never forward either port. Earlier phone builds need updating.
- Camera frames stay on the computer. The local studio displays landmarks. Phones receive status and actions. Speech recognition prefers on-device processing and can use the phone platform’s service. Dictated text travels over the local connection.
- The standard voice commands work without a language model. `--ollama` opts into an existing loopback service for unmatched requests. HandsFree does not start or install that service.
- Live typing pastes into the focused field and attempts to restore plain-text clipboard contents. Other clipboard formats can be lost. Check focus before dictating.
- “Send email” asks for a separate “confirm send” within 12 seconds. Inspect the draft and focus it yourself. The shortcut checks for a browser, but cannot verify the recipient or prove delivery. Use **Stop all** to cancel.

## Develop and verify

```sh
./setup.sh --test
.handsfree/bin/python -m pytest -q
HANDSFREE_VIDEO_TESTS=1 .handsfree/bin/python -m pytest -q tests/test_video.py
.handsfree/bin/python scripts/replay_gestures.py --realtime desktop/demo.mp4 desktop/swipes.mp4
.handsfree/bin/python scripts/replay_gestures.py --realtime --require-fist desktop/guard.mp4
```

The full camera checks use recorded media. No tests need access to your webcam. For Android and iPhone build commands, see their linked guides. The [video test report](docs/VIDEO_TESTS.md) explains the source data, timings, per-clip results and limitations. The [compatibility guide](docs/COMPATIBILITY.md) separates emulated checks from the remaining physical-device work.

The original [hackathon description](Hands_Free_Devpost_Description.md), [product plan](PRD.md) and [migration notes](implementation_plan.md) are retained as background. The [v2 protocol](PROTOCOL.md) describes the current wire format.
