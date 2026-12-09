import Foundation

/// The pairing token that valmiki writes in its home folder, and the links that pair a device with it. The page reads
/// `#t=<token>`, sets its cookie and removes the token from the address.
public enum Pairing {
    /// the token in `<valmiki home>/token`, or nil before the server has made it
    public static func token(settings: ServerSettings, home: String = NSHomeDirectory()) -> String? {
        let url = URL(fileURLWithPath: ChildEnv.expand(settings.home, home: home)).appending(path: "token")
        let t = (try? String(contentsOf: url, encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines)
        return t?.isEmpty == false ? t : nil
    }

    /// the window's first page: it pairs the window, then shows the chat
    public static func windowURL(base: URL, token: String) -> URL {
        URL(string: "#t=" + token, relativeTo: base)!.absoluteURL
    }

    /// the link for a phone, or nil when the server listens on this Mac only, where a phone cannot reach it.
    /// For 0.0.0.0 it names this Mac by `lanHost`, its Bonjour name.
    public static func phoneURL(settings s: ServerSettings, token: String, lanHost: String? = ProcessInfo.processInfo.hostName) -> URL? {
        guard !s.isLocal else { return nil }
        let host = (s.host == "0.0.0.0" || s.host == "::") ? lanHost : s.host
        guard let host, !host.isEmpty else { return nil }
        return URL(string: "http://\(host):\(s.port)/#t=\(token)")
    }

    /// true only for a URL on `base`, the server that the app started
    public static func isServer(_ url: URL?, base: URL?) -> Bool {
        guard let url, let base else { return false }
        return isServer(scheme: url.scheme ?? "", host: url.host() ?? "", port: url.port ?? 0, base: base)
    }

    /// the same check for a web origin (scheme, host and port), as WebKit gives for a microphone request
    public static func isServer(scheme: String, host: String, port: Int, base: URL?) -> Bool {
        guard let base else { return false }
        return scheme == "http" && host == base.host() && port == base.port
    }
}

/// How long the app runs: as Abhyasa and Leela, until you quit it. Closing the window leaves the app, its menu bar mark
/// and the server running, so schedules fire and a paired phone still reaches the server.
public enum Life {
    public static let quitOnLastWindow = false

    /// whether a click on the Dock icon opens the main window again: only when no window shows
    public static func reopen(visibleWindows: Bool) -> Bool { !visibleWindows }
}
