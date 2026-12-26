import SwiftUI

@main
struct BibleSearchApp: App {
    @State private var state = AppState()
    var body: some Scene {
        WindowGroup {
            RootView().environment(state)
        }
    }
}

struct RootView: View {
    @Environment(AppState.self) private var state
    @State private var detent = PresentationDetent.fraction(0.42) // iPhone: peek at the word first
    #if os(iOS)
    @Environment(\.horizontalSizeClass) private var sizeClass
    private var compact: Bool { sizeClass == .compact }
    #else
    private let compact = false
    #endif

    /// iPad / Mac: the inspector column. iPhone: a sheet with a peek height (the inspector's own
    /// compact sheet ignores detents).
    private func panelOpen(compact c: Bool) -> Binding<Bool> {
        Binding(get: { !state.panel.isEmpty && compact == c }, set: { if !$0 && compact == c { state.panel = [] } })
    }

    var body: some View {
        @Bindable var state = state
        // Search, reader, sample questions. The word / name panel is an inspector: a resizable side
        // column on iPad and Mac, a sheet with a peek height on iPhone. It never covers the text, and
        // the text behind stays tappable so another word can be picked while it is open.
        TabView(selection: $state.tab) {
            Tab(state.t("Olvasó", "Reader"), systemImage: "book", value: AppTab.reader) {
                ReaderRoot()
            }
            Tab(state.t("Mintakérdések", "Sample questions"), systemImage: "list.bullet.clipboard", value: AppTab.samples) {
                SamplesView()
            }
            Tab(state.t("Keresés", "Search"), systemImage: "magnifyingglass", value: AppTab.search, role: .search) {
                SearchScreen()
            }
        }
        .tabViewStyle(.sidebarAdaptable)
        .inspector(isPresented: panelOpen(compact: false)) {
            PanelHost().inspectorColumnWidth(min: 280, ideal: 416, max: 720)
        }
        .sheet(isPresented: panelOpen(compact: true)) {
            PanelHost()
                .presentationDetents([.fraction(0.42), .large], selection: $detent)
                .presentationBackgroundInteraction(.enabled)
                .onAppear { detent = .fraction(0.42) }
        }
        .environment(\.openURL, OpenURLAction { state.handle($0) })
        .task {
            // `-q "Mi a hit?"` / `-w G26` as launch arguments: start on that search / word (testing, links)
            if let q = UserDefaults.standard.string(forKey: "q") { state.search(q) }
            if let w = UserDefaults.standard.string(forKey: "w") { state.open(.word(strong: w, osis: "John.3.16", pos: nil)) }
            await state.loadServed()
        }
    }
}

/// The same three buttons on every screen: HU / EN, history, settings.
struct AppToolbar: ViewModifier {
    @Environment(AppState.self) private var state
    func body(content: Content) -> some View {
        content.toolbar {
            ToolbarItemGroup(placement: .primaryAction) {
                Button(state.lang.uppercased()) { state.lang = state.hu ? "en" : "hu" }
                    .help("HU / EN")
                Button(state.t("Előzmények", "History"), systemImage: "clock.arrow.circlepath") { state.show(.history) }
                Button(state.t("Beállítások", "Settings"), systemImage: "gearshape") { state.show(.settings) }
            }
        }
    }
}

extension View {
    func appToolbar() -> some View { modifier(AppToolbar()) }
    /// A reading column: comfortable line length on iPad and Mac.
    func readingColumn() -> some View {
        frame(maxWidth: 720, alignment: .leading).padding(.horizontal).frame(maxWidth: .infinity)
    }
}

/// A quiet capsule with a soft shadow. Not `.glass`: some iPhones draw an outline around that one.
struct SoftButtonStyle: ButtonStyle {
    @Environment(\.colorScheme) private var scheme
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.subheadline)
            .padding(.horizontal, 12)
            .padding(.vertical, 7)
            .background(Color(white: scheme == .dark ? 0.17 : 0.985), in: .capsule)
            .shadow(color: .black.opacity(0.10), radius: 7, y: 2)
            .contentShape(.capsule)
            .opacity(!enabled ? 0.4 : configuration.isPressed ? 0.6 : 1)
    }
}

extension ButtonStyle where Self == SoftButtonStyle {
    static var soft: SoftButtonStyle { .init() }
}

/// Lays its children out in rows, wrapping like words in a paragraph (examples, interlinear words).
struct FlowLayout: Layout {
    var spacing: CGFloat = 8
    var lineSpacing: CGFloat = 8

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        arrange(proposal.width ?? .infinity, subviews).size
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        // wrap at the width that was measured (the proposal), not at bounds.width: bounds is the
        // content's own width, and wrapping again at it could push the last item onto a new line
        // that sizeThatFits never counted, so it overlapped the view below ("+ több vers").
        let width = proposal.width.map { max($0, bounds.width) } ?? bounds.width
        for (p, s) in zip(arrange(width, subviews).points, subviews) {
            s.place(at: CGPoint(x: bounds.minX + p.x, y: bounds.minY + p.y), proposal: .unspecified)
        }
    }

    private func arrange(_ width: CGFloat, _ subviews: Subviews) -> (points: [CGPoint], size: CGSize) {
        var points: [CGPoint] = [], x: CGFloat = 0, y: CGFloat = 0, rowH: CGFloat = 0, maxX: CGFloat = 0
        for s in subviews {
            let size = s.sizeThatFits(.unspecified)
            if x > 0, x + size.width > width { x = 0; y += rowH + lineSpacing; rowH = 0 }
            points.append(CGPoint(x: x, y: y))
            x += size.width + spacing
            rowH = max(rowH, size.height)
            maxX = max(maxX, x - spacing)
        }
        return (points, CGSize(width: maxX, height: y + rowH))
    }
}
