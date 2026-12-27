# HandsFree for iPhone

Open `HandsFreeOffice.xcodeproj` in Xcode 26 or newer. The deployment target is iOS 17. Select the **HandsFreeOffice** scheme and an iPhone. To run on a physical device, use a signing team and bundle identifier you control.

## Try Preview

1. Follow the [desktop setup](../README.md). Start the server from the repository root with `.handsfree/bin/python server/server.py --lan --open-panel` on macOS or Linux, or `.\.handsfree\Scripts\python.exe server\server.py --lan --open-panel` on Windows on a trusted private Wi-Fi network. Omit `--lan` for an iPhone simulator on the same Mac.
2. Enter the computer’s private IPv4 address and current six-digit code. Use `127.0.0.1` on the same Mac’s simulator. Allow Local Network access when prompted. The phone remembers only the address.
3. Tap **Connect**. Compare all four groups of the **Computer ID** with the **Phone** view in the desktop studio or its terminal. **Show full SHA-256** expands all 64 characters. If anything differs, tap **Cancel**. Tap **IDs match** to send the pairing code to the verified computer.
4. Check the **Preview** indicator before trying **Click** or a speech command such as “new tab.” Preview normally uses the real computer camera when you enable **Hand gestures**. Start the server with `--mock-camera <video>` to use a local recording instead. Check for **Video replay** before enabling it. The book icon opens the Guide. The waveform opens Diagnostics.
5. On a physical iPhone, hold the screen up in portrait and start motion. **Recenter** at a comfortable angle. Lower the right edge to check for positive roll, then lower the top edge for positive pitch. Verify a brief knock registers one click. Compare the same moves on Android.
6. Turn off Wi-Fi and restore it. Controls should stay off after reconnecting. **Stop all** keeps the connection. Leaving the app ends the session. Ending the session on the computer requires a new pairing code.

Use `--live` only when ready for real desktop input. Speech recognition prefers on-device processing and can use Apple’s service when unavailable. Each Listen action sends at most one command. “Confirm send” requires a final transcript.

## Computer identity

The [v2 protocol](../PROTOCOL.md) uses encrypted WebSockets on port 8765. Each desktop start creates a new self-signed certificate. Comparing the two displays identifies your computer. You never need to install a certificate or profile. If the address or Computer ID changes unexpectedly, cancel and check the desktop. If verification fails, check the IP, each device’s clock and Local Network permission.

Each manual connection checks the ID again. A separate TLS probe validates the certificate’s IP address and dates without sending the pairing code. After approval the app requires the complete certificate to match, including on automatic retries. It refuses redirects and unencrypted connections. Disconnecting, backgrounding, or an identity change discards the pairing code and certificate.

## Input and recovery

- Before enabling **Hand gestures**, open **Gestures → Customize** on the computer. **Tracking only** means no camera actions are enabled. With **Fist lock**, tuck your thumb into your fist, hold still for 0.65 seconds and start one gesture within five seconds. While tracking, Diagnostics shows the enabled count and scrolling setting.
- **Stop all** is also available in Guide and Diagnostics. The phone stops its sensors and microphone immediately and blocks new input until the computer confirms. If confirmation never arrives, the app disconnects after 15 seconds.
- The phone ignores knocks for 250 ms after centering and around control button presses. Allow a brief pause after a screen tap before testing a knock.
- HandsFree keeps the screen awake while controls are active. Backgrounding the app disconnects and releases local inputs. A lost network can delay the computer’s detection of a disconnect. Use **End session** on the computer for an immediate local stop.
- Test microphone and speech permission denial, VoiceOver, real motion in both directions and camera release on a physical phone. The simulator cannot establish sensor accuracy or behavior on your Wi-Fi.

## Developer checks

From this directory on a Mac with Xcode selected, run the Swift tests and an unsigned simulator build.

```sh
swift test
xcodebuild -project HandsFreeOffice.xcodeproj -scheme HandsFreeOffice \
  -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build
```

The Swift package compiles the same core files as the app. Tests use an in-memory socket, public test certificates evaluated at a fixed date and synthetic motion data. Real sensor direction, speech quality, permission prompts and camera performance still need physical-device testing.
