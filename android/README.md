# HandsFree for Android

This is the native Android controller for the [HandsFree v2 desktop server](../PROTOCOL.md). It uses Kotlin and Jetpack Compose. The phone supplies motion and speech. The computer handles hand tracking, so Android never asks for camera access.

## Build and verify

Use JDK 17, [Android SDK Platform 37.1](https://developer.android.com/about/versions/17/setup-sdk) (`platforms;android-37.1`), Build Tools 37.0.0 and Platform Tools. The [Compose libraries](https://developer.android.com/develop/ui/compose/bom) require compile SDK 37.1. The app targets Android 17 (API 37) and supports Android 8.0 (API 26) or later. Open this `android` directory in Android Studio with support for [Android Gradle plugin 9.3](https://developer.android.com/build/releases/agp-9-3-0-release-notes), or set `JAVA_HOME` and `ANDROID_HOME` and use the included Gradle wrapper. The first build needs internet access for dependencies. Run these commands from this directory. On Windows use `gradlew.bat`.

```sh
./gradlew :controller:test :app:assembleDebug :app:lintDebug
```

The debug APK is `app/build/outputs/apk/debug/app-debug.apk`. Inspect the local reports at `controller/build/reports/tests/test/index.html` and `app/build/reports/lint-results-debug.html`. To test the protocol, motion, speech timing and TLS WebSockets on loopback with only JDK 17, run `./gradlew -PcontrollerOnly :controller:test`.

Choose an Android 8.0 (API 26) or newer phone in Android Studio and run the **app** configuration. For a command-line install, enable USB debugging and connect only the intended phone. Confirm it appears in the first command’s output before continuing.

```sh
adb devices
./gradlew :app:installDebug
adb shell am start -n dev.handsfree.controller/.MainActivity
```

## Pair in Preview

1. Complete the [desktop setup](../README.md). From the repository root start `.handsfree/bin/python server/server.py --lan` on macOS or Linux, or `.\.handsfree\Scripts\python.exe server\server.py --lan` on Windows. Leave out `--live` while testing.
2. Put both devices on the same trusted private Wi-Fi network. Enter the computer’s private IPv4 address without a port and the displayed six-digit code, including any leading zeroes. Android saves only the address. Leave port 8765 private.
3. Tap **Connect**. On Android 17 or later, allow **Nearby devices** if prompted. HandsFree uses [local network access](https://developer.android.com/privacy-and-security/local-network-permission) to reach the IP you entered. If you deny access, open **Settings → Apps → HandsFree → Permissions → Nearby devices**, allow access, then enter the pairing code again.
4. Compare all four groups of the **Computer ID** on the phone with the ID displayed on the computer. **Cancel** if they differ or you can’t check. Use **Show full SHA-256** to compare the entire fingerprint. Only tap **IDs match** after confirming the computer.
5. Verify **Preview** in the app. The computer simulates desktop input. Enabling **Hand gestures** still opens the real computer camera. If the server starts with `--mock-camera path/to/video.mp4`, the phone shows **Video replay** and **Enable** plays the recording instead. The book opens the Guide and the pulse icon opens Diagnostics.
6. If pairing stalls, check the address, `--lan`, port 8765, firewall, Wi-Fi client isolation and both device clocks. Both apps need encrypted pairing support. Disconnect any other controller. Ending the session on the computer changes the code.

The phone checks the computer’s certificate before sending the code. It displays the first 16 hexadecimal characters of the certificate’s SHA-256 fingerprint. After confirmation, HandsFree uses an encrypted WebSocket (`wss://`) with TLS 1.2 or later. It requires the exact certificate you approved, a matching IP address and a valid date. It refuses redirects and unencrypted connections. The code and certificate stay in memory for reconnects and are cleared on disconnect. Every manual connection asks you to compare IDs again. Restarting the desktop server generates a new ID.

For the standard Android Emulator on the same computer, omit `--lan` and enter `10.0.2.2`. The emulator’s `127.0.0.1` refers to Android itself. A physical phone needs the computer’s LAN address.

## Device checklist

- **Computer ID** — Cancel at the comparison screen and verify the computer stays unpaired. Start again, expand the full fingerprint and compare it. Check large text and TalkBack. Restart the desktop server during a session. The phone must reject a changed certificate until you explicitly pair again.
- **Local network** — On Android 17 with permission initially off, verify the prompt first appears after **Connect** to a private IP, including the emulator’s `10.0.2.2`. Deny it and verify the app stays offline. Allow it and pair again. Revoke it in Settings and confirm reopening the app leaves all inputs off. Android 16 and earlier and device loopback (`127.0.0.1`) skip the prompt.
- **Rotation** — With Android auto-rotate enabled, rotate between portrait and landscape during pairing and after connecting. The connection and pending Computer ID comparison should survive rotation. In a wide window the motion pad and other controls scroll separately. **Stop all** stays in the header there and at the bottom in narrow windows. Check both with large text and TalkBack.
- **Motion** — Hold the phone face up in portrait or landscape. Start motion, then **Recenter** at a comfortable angle. Resting angles should be near zero. Lower the screen’s right edge for positive roll and rightward movement. Lower its top edge for positive pitch and downward movement. Check the reverse directions and compare with [iPhone](../ios/README.md). A display rotation, including a 180° flip between landscape orientations, stops motion and knock clicks. Verify pairing stays active and tap **Start motion** to calibrate in the new orientation. Turning a flat phone while the display stays fixed should leave tracking active.
- **Click** — Try the button, then a light knock with motion on. One knock should register one click. Tilt needs a rotation-vector sensor. Knock detection needs linear acceleration. The button works without either.
- **Voice** — Allow microphone access and try “new tab.” Each Listen sends at most one command. Try denying permission and verify the other controls still work. In Preview only, verify that “send email” asks for a separate, final “confirm send” within 12 seconds and that **Stop all** cancels the request.
- **Camera** — Enable gestures and check the computer camera indicator. Test one pose from the Guide. Try **Stop all** during startup and while tracking. Wait for the computer to acknowledge the stop. The phone should remain paired with every input off.
- **Customize** — Stop the camera and change the gesture settings on the computer. Start gestures again. Diagnostics shows the enabled count and one-finger scrolling setting while active. With no gestures enabled, check for **Tracking only**. With **Fist lock** on, tuck your thumb, hold a closed fist still for 0.65 seconds and begin one gesture within 5 seconds. Repeat for each gesture.
- **Recovery** — Interrupt Wi-Fi briefly, then restore it. Reconnecting must leave inputs off. Background the app and check that motion, listening, camera and pairing end. Reopen and pair again. Test large text and TalkBack, including **Stop all** and permission errors.

Speech uses the English (US) Android recognizer. It prefers on-device recognition when available. A platform speech service may process audio over the network. Some devices need an installed language pack or speech service, and a recognizer may not provide interim results. Emulator tests cannot validate physical tap sensitivity, real speech quality or camera conditions.
