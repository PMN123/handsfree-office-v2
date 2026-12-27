import SwiftUI

struct Guide: View {
    var body: some View {
        List {
            Section("Connect") {
                tip("Start the server", "Run HandsFree on your computer. Use the same trusted Wi-Fi. Enter the private IPv4 address and six-digit code shown on the computer.")
                tip("Check Computer ID", "Compare all four groups with the Computer ID on your computer. Tap IDs match to send your code. Cancel if any character differs. The ID changes each time the server starts.")
                tip("Check the mode", "Preview simulates desktop actions. Live controls the computer. Hand gestures use your computer’s camera unless Preview shows Video replay.")
            }
            Section("Motion") {
                tip("Move", "Hold the phone in portrait with the screen facing up. Tap Start motion, then tilt the right edge down to move right or the top edge down to move down.")
                tip("Recenter", "Hold a comfortable neutral position and tap Recenter.")
                tip("Click", "Knock lightly on your phone while motion is on. The Click button also works without motion.")
            }
            Section("Voice") {
                tip("One command per tap", "Tap Listen and say “new tab” or “next slide.” A final result or a 1.3-second pause sends the command. Tap Stop to cancel before it sends.")
                tip("Confirm email", "After a send request, check the message on your computer. Tap Listen and say “confirm send” within 12 seconds to send it.")
                tip("Privacy", "iOS uses on-device recognition where available. Otherwise Apple may process speech. Your phone uses an encrypted connection to the computer you verified.")
            }
            Section("Hand gestures") {
                tip("Video replay", "When Preview shows Video replay, Enable reads a local video on your computer. The webcam stays off. When the clip ends, tap Enable to replay it.")
                tip("Customize", "On your computer, open Gestures → Customize before you enable tracking. Choose the gestures you want, or clear all for Tracking only. No hand gestures trigger actions in that mode.")
                tip("Fist lock", "Tuck your thumb into your fist and hold still for 0.65 seconds. Start one gesture within five seconds. Repeat before each action.")
                tip("Get in frame", "Enable Hand gestures. Face one hand toward the computer camera in good light. Form the pose before you swipe. Pause briefly to repeat.")
                tip("Scroll", "Hold up just your index finger for up or just your little finger for down.")
                tip("One-finger scrolling", "If lifting your little finger is difficult, select One-finger scrolling on the computer. Point, move your hand up or down, then lower it to stop.")
                tip("Switch tabs", "Raise your index and middle fingers. Swipe left for the previous tab or right for the next.")
                tip("Zoom", "Raise your index, middle and ring fingers. Move up to zoom in or down to zoom out.")
                tip("History", "With an open hand, swipe left to go back or right to go forward. Relax your hand after each swipe.")
                tip("Click", "Touch your thumb and index finger together with your other three fingers raised. Release before clicking again.")
                tip("Switch apps", "Hold an open palm still for two seconds. Swipe sideways to choose an app. Make a fist with your thumb tucked to confirm or move out of frame to cancel.")
            }
            Section("Stop") {
                tip("Stop all", "Stops motion, voice and gesture input. Cancels pending email confirmation and keeps your connection. Disconnect or leave the app to end the session.")
            }
        }
        .scrollContentBackground(.hidden)
        .background(Color.paper)
    }

    private func tip(_ title: String, _ body: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.headline).foregroundStyle(Color.ink)
            Text(body).foregroundStyle(Color.muted)
        }
        .padding(.vertical, 6)
        .accessibilityElement(children: .combine)
    }
}

struct Diagnostics: View {
    let streamer: MotionSpeechStreamer

    var body: some View {
        List {
            Section("Connection") {
                LabeledContent("Mode", value: streamer.connection.status)
                LabeledContent("Computer", value: streamer.host.isEmpty ? "Not set" : streamer.host)
                LabeledContent("Last result", value: streamer.lastResult)
            }
            if let settings = streamer.gestureSettings {
                Section("Hand gestures") {
                    LabeledContent("Enabled", value: "\(settings.enabledCount) of \(GestureSettings.total)")
                    if settings.enabledCount == 0 {
                        Text("Tracking only").foregroundStyle(Color.muted)
                    } else {
                        LabeledContent("Fist lock", value: settings.requireFist ? "On" : "Off")
                        LabeledContent("One-finger scrolling", value: settings.pointScroll ? "On" : "Off")
                    }
                }
            }
            Section("Motion") {
                LabeledContent("Sensor", value: streamer.isMotionActive ? "On" : "Off")
                LabeledContent("Roll", value: formatted(streamer.pose.roll, unit: "°"))
                LabeledContent("Pitch", value: formatted(streamer.pose.pitch, unit: "°"))
                LabeledContent("Frame interval", value: formatted(streamer.pose.dt * 1000, unit: " ms"))
                LabeledContent("Phone clicks sent", value: String(streamer.taps))
            }
            .monospacedDigit()
            Section("Pairing help") {
                Text("Use the computer’s Wi-Fi address without a port. Allow Local Network access for HandsFree in Settings. Make sure the computer accepts connections on port 8765.")
            }
        }
        .scrollContentBackground(.hidden)
        .background(Color.paper)
    }

    private func formatted(_ value: Double, unit: String) -> String {
        value.formatted(.number.precision(.fractionLength(1))) + unit
    }
}
