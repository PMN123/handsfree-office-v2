import SwiftUI

extension Color {
    init(rgb: UInt32) {
        self.init(red: Double(rgb >> 16) / 255, green: Double(rgb >> 8 & 0xff) / 255,
                  blue: Double(rgb & 0xff) / 255)
    }

    static let paper = Color(rgb: 0xF6F7F2)
    static let ink = Color(rgb: 0x102E2B)
    static let sea = Color(rgb: 0x08665C)
    static let mintLight = Color(rgb: 0xB6F4DA)
    static let muted = Color(rgb: 0x4A645F)
    static let rule = Color(rgb: 0xCDDAD3)
    static let alertInk = Color(rgb: 0x963D23)
}

struct Emblem: View {
    var body: some View {
        Path(HandMark.path)
            .stroke(Color.mintLight, style: StrokeStyle(lineWidth: 2.9, lineCap: .round, lineJoin: .round))
            .frame(width: 48, height: 48)
            .scaleEffect(0.64)
            .frame(width: 42, height: 42)
            .background(Color.sea, in: RoundedRectangle(cornerRadius: 14))
            .accessibilityHidden(true)
    }
}

struct ActionStyle: ButtonStyle {
    let fill: Color
    let text: Color
    var border: Color = .clear
    var expand = true
    @Environment(\.isEnabled) private var enabled
    @Environment(MotionSpeechStreamer.self) private var streamer: MotionSpeechStreamer?

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.headline)
            .multilineTextAlignment(.center)
            .foregroundStyle(text)
            .padding(.horizontal, 14)
            .padding(.vertical, 10)
            .frame(maxWidth: expand ? .infinity : nil, minHeight: 49)
            .background(fill, in: RoundedRectangle(cornerRadius: 16))
            .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(border, lineWidth: 1.2))
            .contentShape(RoundedRectangle(cornerRadius: 16))
            .opacity(enabled ? (configuration.isPressed ? 0.73 : 1) : 0.52)
            .onChange(of: configuration.isPressed) { _, _ in streamer?.buttonTouched() }
    }
}

struct PairingIllustration: View {
    var body: some View {
        Canvas { context, size in
            let scale = min(size.width / 300, size.height / 140)
            context.translateBy(x: (size.width - 300 * scale) / 2, y: (size.height - 140 * scale) / 2)
            context.scaleBy(x: scale, y: scale)
            let line = StrokeStyle(lineWidth: 2.6, lineCap: .round, lineJoin: .round)

            func box(_ rect: CGRect, _ radius: CGFloat, _ fill: Color, _ edge: Color = .clear) {
                let path = Path(roundedRect: rect, cornerRadius: radius)
                context.fill(path, with: .color(fill))
                context.stroke(path, with: .color(edge), style: line)
            }
            func stroke(_ points: [CGPoint], color: Color = Color.ink) {
                var path = Path()
                path.addLines(points)
                context.stroke(path, with: .color(color), style: line)
            }

            // Low-contrast printed grid, with a few reference marks.
            for x in stride(from: 18, through: 282, by: 12) {
                for y in stride(from: 12, through: 132, by: 12) {
                    if hypot((Double(x) - 150) / 145, (Double(y) - 72) / 70) < 1 {
                        box(CGRect(x: x, y: y, width: 2, height: 2), 1, Color.rule)
                    }
                }
            }
            for (x, y) in [(37.0, 60.0), (182, 13), (258, 94)] {
                stroke([CGPoint(x: x - 4, y: y), CGPoint(x: x + 4, y: y)], color: Color.sea)
                stroke([CGPoint(x: x, y: y - 4), CGPoint(x: x, y: y + 4)], color: Color.sea)
            }

            // Monitor, stand, window and pointer.
            box(CGRect(x: 69, y: 34, width: 140, height: 83), 10, Color.mintLight)
            box(CGRect(x: 113, y: 101, width: 26, height: 21), 3, .white, Color.ink)
            stroke([CGPoint(x: 95, y: 122), CGPoint(x: 157, y: 122)])
            box(CGRect(x: 56, y: 22, width: 140, height: 84), 10, .white, Color.ink)
            box(CGRect(x: 63, y: 29, width: 126, height: 70), 5, Color.mintLight)
            box(CGRect(x: 79, y: 41, width: 73, height: 44), 5, .white, Color.sea)
            stroke([CGPoint(x: 79, y: 52), CGPoint(x: 152, y: 52)], color: Color.sea)
            for x in [85.0, 90, 95] { box(CGRect(x: x, y: 45, width: 2.6, height: 2.6), 1.3, Color.sea) }
            var cursor = Path()
            cursor.addLines([CGPoint(x: 120, y: 61), CGPoint(x: 130, y: 88),
                             CGPoint(x: 136, y: 78), CGPoint(x: 147, y: 75)])
            cursor.closeSubpath()
            context.fill(cursor, with: .color(Color.ink))
            context.stroke(cursor, with: .color(Color.ink), style: line)

            // Phone sends a signal to the display.
            context.translateBy(x: 215, y: 82)
            context.rotate(by: .degrees(10))
            box(CGRect(x: -26, y: -43, width: 49, height: 87), 10, .white, Color.ink)
            box(CGRect(x: -21, y: -38, width: 39, height: 77), 6, Color.sea)
            box(CGRect(x: -8, y: -35, width: 13, height: 4), 2, Color.ink)
            box(CGRect(x: -9, y: 33, width: 15, height: 2), 1, Color.mintLight)
            context.translateBy(x: -15, y: -12)
            context.scaleBy(x: 0.55, y: 0.55)
            context.stroke(Path(HandMark.path), with: .color(Color.mintLight),
                           style: StrokeStyle(lineWidth: 3.5, lineCap: .round, lineJoin: .round))
        }
        .frame(height: 150)
        .accessibilityHidden(true)
    }
}
