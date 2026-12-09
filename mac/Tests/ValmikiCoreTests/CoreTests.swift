import Foundation
import Testing
@testable import ValmikiCore

struct CoreTests {
    @Test func theServerRunsServeWithTheHomeHostAndPort() {
        let s = ServerSettings(host: "127.0.0.1", port: 8811, home: "~/.valmiki")
        #expect(ChildEnv.serverArgs(settings: s, home: "/Users/k") ==
                ["--home", "/Users/k/.valmiki", "serve", "--host", "127.0.0.1", "--port", "8811", "--no-qr"])
    }

    @Test func theServerEnvironmentDropsOtherPythonsAndValmikiVariables() {
        let p = Paths(support: URL(fileURLWithPath: "/s"), caches: URL(fileURLWithPath: "/c"))
        let e = ChildEnv.server(["VIRTUAL_ENV": "/other", "VALMIKI_HOME": "/tmp/x", "UV_CACHE_DIR": "/u", "PATH": "/usr/bin:/extra",
                                 "ANTHROPIC_API_KEY": "k"], home: "/Users/k", paths: p)
        #expect(e["VIRTUAL_ENV"] == "/s/env")
        #expect(e["VALMIKI_HOME"] == nil)
        #expect(e["UV_CACHE_DIR"] == nil)
        #expect(e["ANTHROPIC_API_KEY"] == "k")
        // the env's bin first, then ~/.local/bin, where the claude command lives, and the inherited extra last
        #expect(e["PATH"]!.hasPrefix("/s/env/bin:/Users/k/.local/bin:/opt/homebrew/bin"))
        #expect(e["PATH"]!.hasSuffix(":/extra"))
    }

    @Test func theWindowUsesLoopbackUnlessTheServerListensOnOneOtherAddress() {
        #expect(ServerSettings().base.absoluteString == "http://127.0.0.1:8799/")
        #expect(ServerSettings(host: "0.0.0.0").base.absoluteString == "http://127.0.0.1:8799/")
        #expect(ServerSettings(host: "100.64.1.2", port: 9000).base.absoluteString == "http://100.64.1.2:9000/")
    }

    @Test func thePhoneLinkNeedsAnAddressAPhoneCanReach() {
        #expect(Pairing.phoneURL(settings: ServerSettings(), token: "abc") == nil)
        #expect(Pairing.phoneURL(settings: ServerSettings(host: "100.64.1.2"), token: "abc")?.absoluteString == "http://100.64.1.2:8799/#t=abc")
        #expect(Pairing.phoneURL(settings: ServerSettings(host: "0.0.0.0"), token: "abc", lanHost: "mac.local")?.absoluteString
                == "http://mac.local:8799/#t=abc")
    }

    @Test func theWindowPairsWithTheTokenInTheHomeFolder() throws {
        let d = tempDir()
        let s = ServerSettings(home: d.path)
        #expect(Pairing.token(settings: s) == nil)
        try "tok123\n".write(to: d.appending(path: "token"), atomically: true, encoding: .utf8)
        #expect(Pairing.token(settings: s) == "tok123")
        #expect(Pairing.windowURL(base: s.base, token: "tok123").absoluteString == "http://127.0.0.1:8799/#t=tok123")
    }

    @Test func onlyTheAppsOwnServerCountsAsTheServer() {
        let base = ServerSettings().base
        #expect(Pairing.isServer(URL(string: "http://127.0.0.1:8799/api/bots"), base: base))
        #expect(!Pairing.isServer(URL(string: "http://127.0.0.1:8800/"), base: base))
        #expect(!Pairing.isServer(URL(string: "https://127.0.0.1:8799/"), base: base))
        #expect(!Pairing.isServer(URL(string: "http://example.com:8799/"), base: base))
        #expect(!Pairing.isServer(URL(string: "http://127.0.0.1:8799/"), base: nil))
    }

    @MainActor @Test func theFailureMessageNeverShowsThePairingToken() throws {
        let log = tempDir().appending(path: "server.log")
        try "valmiki on http://127.0.0.1:8799\npair: http://127.0.0.1:8799/#t=SECRETtok-123_x\nTraceback: boom\n"
            .write(to: log, atomically: true, encoding: .utf8)
        let t = Supervisor.tail(log)
        #expect(!t.contains("SECRETtok"))
        #expect(t.contains("pair: http://127.0.0.1:8799/#t=…"))
        #expect(t.contains("Traceback: boom"))
    }

    @Test func aClosedWindowKeepsTheAppRunning() {
        #expect(Life.quitOnLastWindow == false)
        #expect(Life.reopen(visibleWindows: false))
        #expect(!Life.reopen(visibleWindows: true))
    }

    @Test func aChangedLockOrAMissingCommandNeedsASync() throws {
        let p = tempPaths()
        try Lock.writeStamp("abc", paths: p)
        #expect(!Lock.needsSync(hash: "abc", paths: p, isCommand: { _ in true }))
        #expect(Lock.needsSync(hash: "def", paths: p, isCommand: { _ in true }))
        #expect(Lock.needsSync(hash: "abc", paths: p, isCommand: { _ in false }))
    }
}
