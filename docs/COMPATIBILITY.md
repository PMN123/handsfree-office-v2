# Android and iPhone readiness

**Use one desktop server and keep the two native phone apps.** Android is the quickest route to a small physical-device trial because a locally signed debug APK is ready. Test the iPhone build alongside it on the same Mac before changing the gesture thresholds. A difference on only one phone usually calls for checking motion, permissions or connection state first. Both phones use the same desktop webcam pipeline.

## What has been checked

| Target | Local evidence | Still needs a real device or host |
| --- | --- | --- |
| [Android](../android/README.md), 8.0 and newer | Native Kotlin and Compose, min SDK 26, target 37, compile SDK 37.1. All 50 controller tests passed. Lint found no issues. Debug APK built and signature checked. Android 15 and 17 emulators paired with the Mac server. Verified the Android 17 Nearby devices grant, denial and revocation paths. Simulated tilt in four directions, centering, tap, replay, stop and end-session checked. Tested wrong-code recovery, 1.75× font scale, landscape controls, rotated tilt and access to Stop all during motion. | Physical accelerometer noise, tap sensitivity, sensor availability, background restrictions, speech service and TalkBack. Test a lower-end phone near the minimum OS too. |
| [iPhone](../ios/README.md), iOS 17 and newer | SwiftUI, 49 Swift tests passed. Unsigned simulator and device builds succeeded. iPhone 17 simulator on iOS 26.5 paired with the Mac server using a temporary test build that called the production controller methods. Verified click, replay, stop, another click and end-session. Checked three camera settings including tracking only and fist lock. | Sign for a real iPhone. Check motion axes, knock sensitivity, microphone and Local Network prompts, VoiceOver, and an older supported device. |
| macOS desktop | Apple silicon with Python 3.11. Intel Python 3.11 via Rosetta also passed the recording and server tests. Fresh install, both simulated phones, local panel, three interactive replays and the recorded-camera benchmark. Checked desktop input calls using test doubles. | Actual webcam, Accessibility and Automation permissions, real input in the intended apps, and Wi-Fi interruption. |
| Ubuntu 24.04 ARM64, X11 | Isolated VM with Python 3.12. MediaPipe 0.10.18 ran all three recordings. A separate Xvfb test delivered real pointer, click, scroll and shortcut events to a test window. | Typical window managers, physical webcam, clipboard and phone across a real Wi-Fi network. Linux x86-64 uses a different wheel and was not booted here. |
| Native Windows | Tested platform key mapping and executor behavior with substitutes. PowerShell setup is included. | Install and test on Windows itself, including DirectShow capture, focused-browser detection, UTF-8 text entry, key release, and Windows Firewall. |

**No physical phone or user desktop input was used for these checks.** The emulator and simulator exercise real connections to the desktop. They cannot measure sensor feel or speech quality. The recorded benchmark measures instructed movements. It cannot predict how often unrelated activity will trigger commands at your desk.

![Android in landscape with Stop all available during video replay](images/android-landscape.png)

The desktop suite passed **215 tests and 127 subtests** on each of three runtimes. Apple silicon Python 3.11, Intel Python 3.11 under Rosetta and Ubuntu ARM64 Python 3.12 all ran the three recorded videos and the stalled-camera check. Ubuntu reported two protobuf deprecation warnings. Only macOS ran the Mac launcher. The full [paired benchmark](VIDEO_TESTS.md) ran on Apple silicon.

### Why separate native clients

The shared [v2 protocol](../PROTOCOL.md) handles pairing, calibration, input frames, feedback, stop and reconnection. The server owns command routing, app shortcuts and hand tracking. A change to the webcam recognizer applies to both apps.

- Android obtains orientation from the rotation vector or game rotation vector. Knock detection needs a separate linear-acceleration sensor. When sensors are missing the click button remains available. See [Android motion sensors](https://developer.android.com/develop/sensors-and-location/sensors/sensors_motion) and [position sensors](https://developer.android.com/develop/sensors-and-location/sensors/sensors_position).
- Android 17 with this target requires [local network permission](https://developer.android.com/privacy-and-security/local-network-permission) for a private LAN address. Grant Nearby devices when connecting. Earlier Android versions skip that prompt. On iPhone grant Local Network. Both apps verify the computer before sending credentials.
- iPhone uses [Core Motion device motion](https://developer.apple.com/documentation/coremotion/getting-processed-device-motion-data). The app converts the axes into the same convention before transmission. [Running on a physical iPhone](https://developer.apple.com/documentation/xcode/running-your-app-in-simulator-or-on-a-device) requires a development team and device signing.
- The apps use their operating system’s speech services. Platform recognition may require connectivity or an installed language pack. Always test denial and unavailability. See [Android SpeechRecognizer](https://developer.android.com/reference/android/speech/SpeechRecognizer) and [Apple Speech](https://developer.apple.com/documentation/speech).

### Start a development session

On macOS, start from the project root with Python 3.11 available. Stop any earlier server first. [TryPhone.command](../TryPhone.command) runs desktop setup if needed, builds one app and creates a temporary device. It uses only loopback Preview with a recording and never opens a webcam. Use **one** of these commands at a time.

```sh
./TryPhone.command android
./TryPhone.command iphone
./TryPhone.command android --clip guard
./TryPhone.command iphone --clip demo
```

- **Android** needs [the Android build prerequisites](../android/README.md), the latest SDK command-line tools, the Android Emulator and a default system image for Android 17 or 15. On Apple silicon the preferred package is `system-images;android-37.0;default;arm64-v8a`. The launcher checks `ANDROID_HOME`, `ANDROID_SDK_ROOT` or `~/Library/Android/sdk` and uses JDK 17. Only the new emulator receives the debug APK.
- **iPhone** needs [Xcode 26 or newer](../ios/README.md) selected for command-line tools and an installed iOS Simulator runtime with iPhones. This build uses the simulator without a signing account.
- Pick **Phone** in the studio. Follow the [pairing steps](../README.md#pair-a-phone) with the matching address below. Use **Enable** for video replay. `--clip swipes` is the default. `--clip guard` turns on fist lock. `--headless` leaves the browser and phone windows closed for automated checks. Press Ctrl+C in the launching terminal to stop the server and remove the phone. Ending just the pairing lets you reconnect.

To use an existing simulator or a physical phone instead, complete [desktop setup](../README.md#start-the-desktop), start the app yourself and run the server manually. For a physical phone add `--lan`.

```sh
.handsfree/bin/python server/server.py --open-panel --mock-camera desktop/swipes.mp4
```

| Controller | Computer address to enter | Server |
| --- | --- | --- |
| iPhone Simulator on the same Mac | `127.0.0.1` | Local only |
| [Android Emulator](https://developer.android.com/studio/run/emulator-networking) on the same computer | `10.0.2.2` | Local only |
| Physical phone on trusted private Wi-Fi | Computer’s displayed private IPv4 address, without a port | Add `--lan` |

Choose **Phone** in the studio. Pair one phone at a time with the current code. Check the **Computer ID** on the phone against the studio. Confirm only a match. Restarting the server changes the ID. A phone needs the new code after **End session**. A simulator cannot reach another host via `127.0.0.1`. Client isolation on campus or guest Wi-Fi may block pairing. Use an isolated private network and leave port 8766 bound to loopback. Never expose port 8765 publicly.

## Next milestones

1. **Establish a physical baseline.** Install the Android debug build only on the intended test phone. Select your own team and bundle identifier for iPhone in Xcode. Use Preview with the exact same recording on both, then restart without `--mock-camera` to test the computer webcam. A phone never needs camera permission.
2. **Compare motion and speech.** Run the sequence below on two phones in portrait. Record OS versions, model, available sensors, position at rest, observed commands and any missed stops. Store counts and timings only. Repeat on a second Android model with different sensors before tuning a shared threshold.
3. **Verify Live on each desktop separately.** Start on the Mac with an empty document and a browser test page. Limit camera actions with `--only pinch,tabs --require-fist`. Use the [fist lock demo](../desktop/replay.html?clip=guard) in Preview first. Keep **End session** visible. Test cancellation and key release before adding commands. Repeat on native Windows, then a real X11 session.
4. **Before distribution**, independently review [certificate verification](../PROTOCOL.md), failed pairing, network changes and expiration. Exercise the ID comparison with first-time users and assistive technologies. Review microphone and network disclosures, release signing, app identifiers and current [Google Play target requirements](https://developer.android.com/google/play/requirements/target-sdk). The APK is a debug build. No store or beta distribution is configured here.

### Suggested physical acceptance checks

These are proposed checks for the next test round. The results are still open.

| Test | What to observe |
| --- | --- |
| Pair and stop | An incorrect code fails. A second phone cannot take control. No sensor starts on connection. Stop all during camera startup and again during playback. After acknowledgment the phone stays connected, motion and camera are off, and a fresh click works. |
| Same video on both phones | With default gestures and `swipes.mp4`, the expected sequence is Back, Forward, Previous tab, Next tab. With `demo.mp4`, expect three up-scrolls, one click and five down-scrolls. With `--mock-camera desktop/guard.mp4 --require-fist`, expect one click and a return to the locked state. Playback ends by itself. Immediately start again and verify the camera state. |
| Tilt and recenter | Recenter flat and again at a comfortable angle. Rest for 30 seconds. Check drift, then tilt each way ten times. Lower right edge to move right, lower top edge to move down. Compare signs and time to settle in the desktop monitor. |
| Knock and button | Twenty deliberate knocks and twenty screen clicks on each phone. Count missed, double and accidental clicks while repositioning. Test missing hardware and denial of motion access. |
| Speech | Say the same five commands twice. Count duplicate or wrong transcripts, then try silence, denial, backgrounding and a language pack unavailable offline. Test “send email,” “confirm send” and the timeout in Preview only. |
| Recovery | End the session on the computer while moving. Turn Wi-Fi off and back on in another run. Background the app. A disconnect releases the switcher. Reconnection always leaves controls off. A few already-sent motion frames can arrive after stopping motion. Use Stop all to discard queued work. |
| Camera | Try either hand, bright and dim conditions, glasses or rings, clutter and people moving behind you. Include two minutes of ordinary typing and talking. Count unwanted actions separately. Compare fist lock off and on. Check the camera indicator after Stop all and after disconnect. |
| Accessibility | Try large text, TalkBack or VoiceOver, the one-finger scroll setting and pinch-only practice. Verify that Stop all remains reachable in the Guide and Diagnostics. |

### Host notes

- **macOS** may request Camera for webcam tracking and Accessibility or Automation for Live input. Grant these only to the process you launch and only for the features you intend to use.
- **Linux** requires an X11 session for global input. On Ubuntu the test environment used `python3-venv`, `python3-dev`, `python3-tk`, `build-essential`, `libgl1`, `libglib2.0-0`, `libportaudio2`, `xdotool`, `xclip` and `xdg-utils`. The optional isolated smoke test also needs `xvfb` and `xauth`. Run `xvfb-run -a .handsfree/bin/python -m pytest -q` on a headless host, then `./scripts/check_x11.sh`. Linux ARM64 and Intel macOS use MediaPipe 0.10.18 and OpenCV 4.11. The other configured platforms request MediaPipe 0.10.35.
- **Windows** should run the native interpreter and `setup.ps1`. Restrict inbound access to the private network. Live input into elevated or protected windows is outside the tested scope.
- Native Wayland windows, ChromeOS host control and WSL-to-Windows desktop control are outside the supported scope. Browser actions depend on the foreground app. Opening a browser when one is missing does not guarantee a tab has already switched.
