import SwiftUI

struct ComputerVerification: View {
    let streamer: MotionSpeechStreamer
    let candidate: ComputerIdentity
    @State private var showFull = false
    @AccessibilityFocusState private var headingFocused: Bool
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        VStack(spacing: 18) {
            Image(systemName: "lock.shield")
                .font(.system(size: 44, weight: .medium))
                .foregroundStyle(Color.sea)
                .frame(width: 86, height: 86)
                .background(Color.mintLight, in: Circle())
                .accessibilityHidden(true)

            Text("Check Computer ID")
                .font(.largeTitle.bold())
                .tracking(-1)
                .accessibilityAddTraits(.isHeader)
                .accessibilityFocused($headingFocused)
            Text("Compare these four groups with the Computer ID shown on your computer at \(streamer.host). If they differ, cancel.")
                .foregroundStyle(Color.muted)
            VStack(spacing: 14) {
                digits(Array(candidate.groups.prefix(4)), font: .title2.bold())
                Divider()
                DisclosureGroup("Show full SHA-256", isExpanded: $showFull) {
                    digits(candidate.groups, font: .body.weight(.semibold))
                        .padding(.vertical, 8)
                }
                .font(.subheadline.weight(.semibold))
                .frame(minHeight: 44)
            }
            .padding(16)
            .background(.white, in: RoundedRectangle(cornerRadius: 20))
            .overlay(RoundedRectangle(cornerRadius: 20).strokeBorder(Color.rule))

            Text("Your pairing code stays on this phone until you confirm.")
                .font(.subheadline)
                .foregroundStyle(Color.muted)
            VStack(spacing: 12) {
                Button("IDs match") { streamer.confirm(candidate) }
                    .buttonStyle(ActionStyle(fill: Color.sea, text: .white))
                    .accessibilityHint("Connects to the verified computer and sends the pairing code.")
                Button("Cancel") { streamer.cancel(candidate) }
                    .buttonStyle(ActionStyle(fill: .white, text: Color.sea, border: Color.sea))
            }
        }
        .multilineTextAlignment(.center)
        .padding(24)
        .onAppear { headingFocused = true }
    }

    private func digits(_ groups: [String], font: Font) -> some View {
        let columns = typeSize >= .accessibility3 ? 1 : (typeSize >= .xLarge ? 2 : 4)
        return LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 6), count: columns), spacing: 8) {
            ForEach(groups.indices, id: \.self) { index in
                Text(verbatim: groups[index])
                    .font(font.monospaced())
                    .foregroundStyle(Color.ink)
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
                    .speechSpellsOutCharacters()
            }
        }
    }
}
