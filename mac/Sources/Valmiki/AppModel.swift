import AppKit
import Observation
import ServiceManagement
import ValmikiCore

/// The state of the app: the supervisor, the web view, the menu bar mark and the settings.
@MainActor @Observable
final class AppModel {
    static let shared = AppModel()

    let supervisor: Supervisor
    let web = WebController()
    @ObservationIgnored let mark = MenuMark()
    @ObservationIgnored var openMain: (() -> Void)?

    init() {
        supervisor = Supervisor(paths: .user, pin: Bundle.main.resourceURL?.appending(path: "Pin"), settings: Prefs.load())
        supervisor.onReady = { [weak self] base in self?.ready(base) }
    }

    func launch() {
        mark.onOpen = { [weak self] in self?.showWindow() }
        mark.onCopyPhoneLink = { [weak self] in self?.copyPhoneLink() }
        mark.onLogin = { LoginItem.toggle() }
        mark.onSettings = { NSApp.activate(); NSApp.sendAction(Selector(("showSettingsWindow:")), to: nil, from: nil) }
        mark.onQuit = { NSApp.terminate(nil) }
        mark.status = { [weak self] in self?.statusLine ?? "" }
        mark.phoneLinkReady = { [weak self] in self?.phoneLink != nil }
        mark.loginOn = { LoginItem.isOn }
        mark.install()
        start()
    }

    func start() { Task { await supervisor.start() } }

    /// the window pairs itself with the token in valmiki's home, then the page shows the chat
    private func ready(_ base: URL) {
        web.base = base
        if let t = Pairing.token(settings: supervisor.settings) { web.load(Pairing.windowURL(base: base, token: t)) }
        else { web.load(base) }
    }

    var statusLine: String {
        switch supervisor.phase {
        case .ready: supervisor.settings.isLocal ? "Running on this Mac" : "Running at \(supervisor.settings.host):\(supervisor.settings.port)"
        case .syncing, .starting, .idle: "Starting…"
        case .needsUV: "Needs uv"
        case .failed: "Stopped"
        }
    }

    var phoneLink: URL? {
        guard case .ready = supervisor.phase, let t = Pairing.token(settings: supervisor.settings) else { return nil }
        return Pairing.phoneURL(settings: supervisor.settings, token: t)
    }

    func copyPhoneLink() {
        guard let u = phoneLink else { return }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(u.absoluteString, forType: .string)
    }

    func showWindow() {
        NSApp.activate()
        if let w = NSApp.windows.first(where: { $0.identifier?.rawValue.hasPrefix("main") == true }) { w.makeKeyAndOrderFront(nil) }
        else { openMain?() }
    }

    func apply(_ s: ServerSettings) {
        Prefs.save(s)
        supervisor.settings = s
        start()
    }

    func quit() { supervisor.stop() }
}

/// The settings in UserDefaults.
enum Prefs {
    static let d = UserDefaults.standard

    static func load() -> ServerSettings {
        let port = d.integer(forKey: "port")
        return ServerSettings(host: d.string(forKey: "host") ?? ServerSettings.defaultHost,
                              port: port > 0 ? port : ServerSettings.defaultPort,
                              home: d.string(forKey: "home") ?? ServerSettings.defaultHome)
    }

    static func save(_ s: ServerSettings) {
        d.set(s.host, forKey: "host")
        d.set(s.port, forKey: "port")
        d.set(s.home, forKey: "home")
    }
}

/// Open at Login, so a schedule set for 9:00 runs after the Mac restarts.
enum LoginItem {
    static var isOn: Bool { SMAppService.mainApp.status == .enabled }

    static func toggle() {
        do { if isOn { try SMAppService.mainApp.unregister() } else { try SMAppService.mainApp.register() } }
        catch {
            let a = NSAlert()
            a.messageText = "Valmiki could not change Open at Login"
            a.informativeText = error.localizedDescription + "\n\nMove Valmiki to the Applications folder, then try again."
            a.runModal()
        }
    }
}
