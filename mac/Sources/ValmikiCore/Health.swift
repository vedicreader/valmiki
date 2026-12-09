import Foundation

public enum HealthError: Error, Equatable { case timedOut, exited }

/// The call to valmiki's `/api/health`, which needs no pairing token.
public enum Health {
    /// a session that never uses a proxy, so a system proxy cannot catch loopback calls
    public static let session: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.connectionProxyDictionary = [:]
        c.timeoutIntervalForRequest = 2
        return URLSession(configuration: c)
    }()

    /// true when `/api/health` gives `{"ok": true}`
    public static func check(_ base: URL) async -> Bool {
        guard let (d, r) = try? await session.data(from: base.appending(path: "api/health")),
              (r as? HTTPURLResponse)?.statusCode == 200,
              let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] else { return false }
        return j["ok"] as? Bool == true
    }

    /// waits until `/api/health` is ok; stops early when `alive` gives false, because the server stopped
    public static func wait(_ base: URL, timeout: Duration, every: Duration = .milliseconds(200),
                            alive: @escaping @Sendable () -> Bool = { true }) async throws {
        let clock = ContinuousClock()
        let end = clock.now + timeout
        while clock.now < end {
            if await check(base) { return }
            guard alive() else { throw HealthError.exited }
            try await Task.sleep(for: every)
        }
        throw HealthError.timedOut
    }
}
