import SwiftUI
import AppKit
import WebKit
import ValmikiCore

struct WebView: NSViewRepresentable {
    let web: WebController
    func makeNSView(context: Context) -> WKWebView { web.view }
    func updateNSView(_ v: WKWebView, context: Context) {}
}

struct MainView: View {
    let model: AppModel

    var body: some View {
        switch model.supervisor.phase {
        case .ready:
            WebView(web: model.web)
        case .syncing(let line):
            FirstRunView(line: line)
        case .needsUV:
            NeedsUVView { model.start() }
        case .starting, .idle:
            VStack(spacing: 12) {
                ProgressView()
                Text("Starting Valmiki…").foregroundStyle(.secondary)
            }.frame(maxWidth: .infinity, maxHeight: .infinity)
        case .failed(let message):
            FailedView(message: message) { model.start() }
        }
    }
}

/// The first launch: uv gets Python and the packages one time.
struct FirstRunView: View {
    let line: String

    var body: some View {
        VStack(spacing: 24) {
            Header(title: "Setting up Valmiki",
                   text: "Valmiki gets Python and its packages one time. This step needs the internet. It can take a few minutes.")
            VStack(spacing: 8) {
                ProgressView().progressViewStyle(.linear).frame(width: 320)
                Text(line).font(.callout.monospaced()).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
                    .frame(maxWidth: 480)
            }
        }.padding(40).frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// No uv on this Mac. The cask installs it; this is for a copy of the app from the zip.
struct NeedsUVView: View {
    let retry: () -> Void

    var body: some View {
        VStack(spacing: 24) {
            Header(title: "Valmiki needs uv",
                   text: "Valmiki uses uv to get Python and its packages. To install uv, run this command in Terminal. Then click Retry.")
            HStack(spacing: 12) {
                Text(ChildEnv.uvInstall).font(.body.monospaced()).textSelection(.enabled)
                Button("Copy") {
                    NSPasteboard.general.clearContents()
                    NSPasteboard.general.setString(ChildEnv.uvInstall, forType: .string)
                }.buttonStyle(.borderless)
            }
            Button("Retry", action: retry).buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
        }.padding(40).frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

struct FailedView: View {
    let message: String
    let again: () -> Void

    var body: some View {
        VStack(spacing: 24) {
            Header(title: "Valmiki stopped", text: "What happened:")
            ScrollView {
                Text(message).font(.callout.monospaced()).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
            }.frame(maxWidth: 560, maxHeight: 220)
            Button("Start again", action: again).buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
        }.padding(40).frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// The title and the one plain paragraph at the top of each window view.
struct Header: View {
    let title: String
    let text: String

    var body: some View {
        VStack(spacing: 8) {
            Text(title).font(.title.weight(.semibold))
            Text(text).font(.body).multilineTextAlignment(.center).foregroundStyle(.secondary).frame(maxWidth: 420)
        }
    }
}

/// Address, port and data folder. Apply saves them and starts the server again.
struct SettingsView: View {
    let model: AppModel
    @State private var s = Prefs.load()
    @State private var port = String(Prefs.load().port)

    private var edited: ServerSettings { var e = s; e.port = Int(port) ?? 0; return e }
    private var valid: Bool { (1024...65535).contains(edited.port) && !s.host.isEmpty && !s.home.isEmpty }

    var body: some View {
        Form {
            Section("Server") {
                TextField("Address", text: $s.host, prompt: Text(ServerSettings.defaultHost))
                Note("127.0.0.1 keeps Valmiki on this Mac. To reach it from your phone, use this Mac's Tailscale address. Do not use 0.0.0.0 on a shared network: anyone on it could reach a bot that runs commands.")
                TextField("Port", text: $port)
                Note("A paired phone keeps this port. If you change it, pair the phone again.")
                HStack {
                    TextField("Data folder", text: $s.home)
                    Button("Choose…") { choose() }
                }
                Note("Bots, chats and the pairing token. The valmiki command in Terminal uses ~/.valmiki too.")
            }
            HStack(spacing: 12) {
                Spacer()
                Button("Use the defaults") { s = ServerSettings(); port = String(ServerSettings.defaultPort) }.buttonStyle(.borderless)
                Button("Apply") { model.apply(edited) }.buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
                    .disabled(!valid || edited == model.supervisor.settings)
            }.padding(.top, 8)
        }
        .padding(24).frame(width: 520)
    }

    private func choose() {
        let p = NSOpenPanel()
        p.canChooseFiles = false
        p.canChooseDirectories = true
        p.canCreateDirectories = true
        p.allowsMultipleSelection = false
        let home = NSHomeDirectory()
        guard p.runModal() == .OK, let u = p.url else { return }
        s.home = u.path.hasPrefix(home + "/") ? "~" + u.path.dropFirst(home.count) : u.path
    }
}

/// A quiet line under a setting, at a size that stays legible.
struct Note: View {
    let text: String
    init(_ text: String) { self.text = text }
    var body: some View { Text(text).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true) }
}
