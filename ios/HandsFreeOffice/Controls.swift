import SwiftUI

struct Controls: View {
    let streamer: MotionSpeechStreamer
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var narrow = false

    var body: some View {
        VStack(spacing: 14) {
            adaptiveRow {
                VStack(alignment: .leading, spacing: 3) {
                    Text(streamer.host).font(.headline.monospacedDigit())
                    Text(streamer.connection.controlSummary)
                        .font(.footnote)
                        .foregroundStyle(Color.muted)
                }
                Spacer(minLength: 0)
                Button("Disconnect", action: streamer.disconnect)
                    .font(.subheadline.bold())
                    .foregroundStyle(Color.sea)
                    .frame(minHeight: 44)
            }
            if let warning = streamer.warning { Notice(message: warning) }
            motionPad.disabled(streamer.stoppingAll)
            VStack(spacing: 0) {
                control(title: "Voice", symbol: "mic", detail: voiceDetail,
                        action: streamer.voice.active ? "Stop" : "Listen",
                        active: streamer.voice.active, perform: streamer.toggleVoice)
                Divider()
                control(title: "Hand gestures", symbol: "hand.raised", detail: streamer.cameraDetail,
                        action: streamer.camera == .off ? "Enable" : "Stop",
                        active: streamer.camera == .on, perform: streamer.toggleCamera)
                    .disabled(streamer.camera == .stopping)
            }
            .disabled(streamer.stoppingAll)
            .padding(.horizontal, 16)
            .background(.white, in: RoundedRectangle(cornerRadius: 22))
            .overlay(RoundedRectangle(cornerRadius: 22).strokeBorder(Color.rule))
            adaptiveRow {
                Label("Activity", systemImage: "clock").fontWeight(.semibold)
                Spacer(minLength: 0)
                Text(streamer.activity).multilineTextAlignment(.trailing)
            }
            .font(.subheadline)
            .foregroundStyle(Color.muted)
            .accessibilityElement(children: .combine)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 8)
        .onGeometryChange(for: Bool.self) { $0.size.width < 355 } action: { narrow = $0 }
    }

    private var voiceDetail: String {
        switch streamer.voice.status {
        case .idle: "One command at a time"
        case .requesting: "Waiting for permission"
        case .listening: "Listening…"
        }
    }

    private func control(title: String, symbol: String, detail: String, action: String, active: Bool,
                         perform: @escaping () -> Void) -> some View {
        adaptiveRow {
            HStack(spacing: 12) {
                Image(systemName: symbol)
                    .font(.title2)
                    .foregroundStyle(Color.sea)
                    .frame(width: 27)
                VStack(alignment: .leading, spacing: 4) {
                    Text(title).font(.headline)
                    Text(detail).font(.footnote).foregroundStyle(Color.muted)
                }
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 0)
            Button(action, action: perform)
                .buttonStyle(ActionStyle(fill: active ? Color.sea : Color.mintLight.opacity(0.5),
                                         text: active ? .white : Color.ink, expand: false))
                .accessibilityLabel("\(action) \(title)")
        }
        .padding(.vertical, 14)
    }

    private func adaptiveRow<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        let layout = typeSize >= .xxLarge || narrow ? AnyLayout(VStackLayout(alignment: .leading, spacing: 5))
                                          : AnyLayout(HStackLayout(spacing: 6))
        return layout { content() }.frame(maxWidth: .infinity, alignment: .leading)
    }

    private var motionPad: some View {
        VStack(spacing: 12) {
            adaptiveRow {
                Text("Motion").font(.title2.bold())
                Spacer(minLength: 0)
                Button(action: streamer.toggleMotion) {
                    Label(streamer.isMotionActive ? "Stop motion" : "Start motion",
                          systemImage: streamer.isMotionActive ? "pause.fill" : "play.fill")
                }
                .buttonStyle(ActionStyle(fill: Color.mintLight, text: Color.ink, expand: false))
            }
            TiltGauge(pose: streamer.pose, active: streamer.isMotionActive)
            Text(streamer.isMotionActive ? "Tilt to move. Knock lightly to click." : "Hold your phone steady as you start.")
                .font(.subheadline)
                .multilineTextAlignment(.center)
            adaptiveRow {
                Button(action: streamer.recenter) {
                    Label("Recenter", systemImage: "scope")
                }
                .buttonStyle(ActionStyle(fill: .clear, text: .white, border: .white))
                .disabled(!streamer.isMotionActive)
                Button(action: streamer.click) {
                    Label("Click", systemImage: "cursorarrow.click")
                }
                .buttonStyle(ActionStyle(fill: .white, text: Color.ink))
            }
        }
        .padding(18)
        .foregroundStyle(.white)
        .background(Color.ink, in: RoundedRectangle(cornerRadius: 26))
    }
}

private struct TiltGauge: View {
    let pose: Pose
    let active: Bool

    var body: some View {
        Canvas { context, size in
            let center = CGPoint(x: size.width / 2, y: size.height / 2)
            context.translateBy(x: center.x, y: center.y)

            for x in stride(from: 0, through: Int(center.x / 14), by: 1) {
                for y in -3...3 where x != 0 && y != 0 {
                    for sign in [-1, 1] {
                        let dot = CGRect(x: x * sign * 14 - 1, y: y * 14 - 1, width: 2, height: 2)
                        context.fill(Path(ellipseIn: dot), with: .color(Color.mintLight.opacity(0.28)))
                    }
                }
            }

            var axes = Path()
            axes.move(to: CGPoint(x: -center.x, y: 0))
            axes.addLine(to: CGPoint(x: center.x, y: 0))
            axes.move(to: CGPoint(x: 0, y: -center.y))
            axes.addLine(to: CGPoint(x: 0, y: center.y))
            context.stroke(axes, with: .color(Color.mintLight.opacity(0.45)))
            for r in [18, 42] {
                let rect = CGRect(x: -r, y: -r, width: 2*r, height: 2*r)
                context.stroke(Path(ellipseIn: rect), with: .color(Color.mintLight.opacity(0.55)),
                               style: StrokeStyle(lineWidth: 1, dash: r == 42 ? [3, 4] : []))
            }
            let dx = min(1, max(-1, pose.roll / 25)) * (center.x - 12)
            let dy = min(1, max(-1, pose.pitch / 25)) * (center.y - 12)
            context.translateBy(x: dx, y: dy)
            let dot = Path(ellipseIn: CGRect(x: -8, y: -8, width: 16, height: 16))
            context.fill(dot, with: .color(active ? Color.mintLight : .white))
            context.stroke(dot, with: .color(Color.mintLight.opacity(0.3)), lineWidth: 6)
        }
        .frame(height: 112)
        .accessibilityHidden(true)
    }
}
