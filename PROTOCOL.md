# HandsFree controller protocol · v2

Both native phones speak the same protocol to the desktop. This contract supersedes PRD §6 for pairing, calibration, camera feedback and session lifetime.

## Connect

Use a trusted private network. Send one UTF-8 JSON object per WebSocket text frame to `wss://<computer-ip>:8765/` over TLS 1.2 or later. Both phone apps and the server must be updated together. Never expose these ports to the internet. The local studio on `http://127.0.0.1:8766/` requires the exact loopback host and a same-origin WebSocket. It can reveal the pairing code and must stay local.

### Verify the desktop before sending the code

- At startup the server generates an ephemeral self-signed P-256 certificate for the current private IPv4 addresses, loopback and the Android emulator host alias. Its lifetime is 24 hours. A restart changes both the certificate and the code. Restart after a network change, and check clocks if verification fails.
- On manual Connect, a phone first obtains the server certificate over TLS without sending credentials. The **Computer ID** is the first 16 uppercase hexadecimal digits of SHA-256 of the DER leaf, displayed in groups of four. Compare all four groups against the **Phone** view or the terminal. Expand the full 64 digits for a complete comparison. Cancel on any mismatch.
- After confirmation the phone pins the entire certificate for that pairing and verifies the IP address and validity on the encrypted connection. Never follow redirects, silently trust a replacement certificate or retry in cleartext. Rejection or an identity change requires a new explicit Connect. Self-signed certificates have no public authority vouching for the machine. Verification depends on the person comparing the two displays.
- Settings store only the host. A six-digit pairing code, including any initial zeroes, lives in memory. Pair one phone at a time. Five failed codes block further attempts for up to 30 seconds. **End session** rotates the code and closes the connection. No system certificate installation is needed.

### Complete the handshake

1. The computer sends `{"type":"hello","from":"server","ok":true,"protocol":2,"pairing_required":true,"preview":true}`. With preview enabled the computer simulates actions, including motion. The webcam is still real if enabled.
2. The phone sends `{"type":"hello","code":"012345"}` once, after the greeting. A different server or a missing version must halt pairing before sending the code.
3. Only `{"type":"hello_ack","ok":true,"protocol":2,"preview":true}` means connected. Always show Preview or Live. A Preview acknowledgment can include `"mock_camera":true` when the server uses a local file. The phone then labels gestures as replay and never receives a path, video or landmarks. Otherwise enabling gestures uses the computer webcam. No input starts automatically.
4. `{"ok":false,"error":"pairing_failed"}`, `pairing_limited` or `controller_busy` stops retries. Otherwise reconnect after unexpected transport loss at 0.5, 1, 2, 4, then 6 seconds, with the in-memory code. Explicit disconnect cancels retries. Drop queued input on loss. Stop sensors, speech and camera on loss or backgrounding. Reconnecting never rearms input.

## Control frames

| Phone sends | Successful result |
| --- | --- |
| `{"type":"gesture","kind":"stop_all"}` | `inputs_stopped` stops the webcam, cancels pending confirmation, releases the switcher and clears movement history while staying paired |
| `{"type":"gesture","kind":"motion_started"}` | `motion_started` clears old smoothing and tap state |
| `{"type":"gesture","kind":"tilt_angles","roll_deg":12.5,"pitch_deg":0.0,"dt":0.017}` | `tilt_angles_ok` |
| `{"type":"gesture","kind":"tap"}` | `click_ok` or `click_ignored` |
| `{"type":"gesture","kind":"swipe","direction":"left"}` | `history_back`, `history_forward`, `scroll_up` or `scroll_down` for left, right, up or down |
| `{"type":"gesture","kind":"gestures_toggle","enabled":true}` | `gestures_on` after first frame, `gestures_off` when stopped or `gestures_unavailable` |
| `{"type":"command","text":"new tab"}` | action status plus `via` for the local command route |

On a successful `gestures_on` reply, nondefault camera settings appear as `"require_fist":true`, `"point_scroll":false` and `"enabled_count":2`, for example. If absent, assume no lock, standard scrolling and all seven gestures enabled. Zero means tracking only. Show these settings only while the camera is on. Read fresh values on every start because the studio can change them while paired. No video or landmark coordinates travel to the phone.

Replies use `{"ok":true,"result":"motion_started"}` or `{"ok":false,"error":"invalid_gesture"}`. Ignore frequent tilt acknowledgments in the activity display. A tilt acknowledgment with `"dropped":true` retires the sample without cursor movement. The server can reply `input_busy` to other input during a backlog. Stop all jumps ahead of that queue. Wait for `inputs_stopped` even if the previous request returns `interrupted`. Camera errors can also arrive asynchronously as `{"ok":false,"result":"gestures_unavailable","error":"camera_unavailable"}`. Camera feedback has `{"type":"camera_action","ok":true,"result":"next_tab"}`. Never optimistically assume the camera is active.

## Physical parity

Portrait, screen up. Center on the first fused reading and on **Recenter** (send motion_started again). Send the shortest angular differences in degrees from this neutral pose. Tilt the right edge down for positive roll (cursor right), top edge away/down for positive pitch (cursor down). Core Motion uses roll and negative pitch. Android uses rotation vector orientation with signs matched to this convention. The server applies a dominant axis, a 10° dead zone and a 25° saturation angle. Use monotonic seconds for dt, target 60 Hz, valid range 0.0005 to 0.2 s with 1/30 s fallback. Drop stale motion instead of replaying it.

Tap uses linear acceleration magnitude above 1.10 g, one per impulse with 250 ms cooldown and 100 ms server debounce. A screen Click button sends the same frame. Speech sends one final or 1.3 s stable partial per utterance. Do not log codes, dictated text or raw payloads.

An explicit “send email” requires a separate, final “confirm send” utterance within 12 seconds. A new command, Stop all, disconnection or session end clears that pending request. The desktop ends a session with close code 1000 and reason `session_ended`, then requires a fresh code. Treat this close and policy close 1008 as terminal.
