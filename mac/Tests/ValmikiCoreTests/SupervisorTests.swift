import Foundation
import Testing
@testable import ValmikiCore

@MainActor func fake(die: Double, port: Int = freePort()) -> Supervisor {
    let s = Supervisor(paths: tempPaths(), pin: nil, settings: ServerSettings(port: port))
    s.healthTimeout = .seconds(15)
    s.serverLaunch = { st in py(fakeValmiki, [String(st.port), String(die)]) }
    return s
}

@MainActor @Suite(.serialized) struct SupervisorTests {
    @Test func startsOnTheFixedPortWaitsForHealthAndStops() async throws {
        let port = freePort()
        let s = fake(die: 0, port: port)
        await s.start()
        guard case .ready(let base) = s.phase else { Issue.record("phase \(s.phase)"); return }
        #expect(base == Port.base(port))
        #expect(await Health.check(base))
        s.stop()
        #expect(!s.isRunning)
        #expect(s.phase == .idle)
        #expect(await !Health.check(base))
    }

    @Test func anotherValmikiOnThePortIsNamedAndLeftRunning() async throws {
        let first = fake(die: 0)
        await first.start()
        guard case .ready(let base) = first.phase else { Issue.record("phase \(first.phase)"); return }
        let second = fake(die: 0, port: first.settings.port)
        await second.start()
        guard case .failed(let msg) = second.phase else { Issue.record("phase \(second.phase)"); first.stop(); return }
        #expect(msg.hasPrefix("Another valmiki server already uses port \(first.settings.port)"))
        #expect(await Health.check(base))
        first.stop()
    }

    @Test func anotherProgramOnThePortIsNamed() async throws {
        let port = freePort()
        let squatter = Process()
        squatter.executableURL = python
        squatter.arguments = ["-c", "import socket, time; s = socket.socket(); s.bind(('127.0.0.1', \(port))); s.listen(); print('up', flush=True); time.sleep(30)"]
        let out = Pipe()
        squatter.standardOutput = out
        try squatter.run()
        _ = out.fileHandleForReading.availableData
        defer { squatter.terminate() }
        let s = fake(die: 0, port: port)
        await s.start()
        guard case .failed(let msg) = s.phase else { Issue.record("phase \(s.phase)"); return }
        #expect(msg.hasPrefix("Another program uses port \(port)"))
    }

    @Test func aCrashGivesAMessageAndStartAgainWorks() async throws {
        let s = fake(die: 1.0)
        await s.start()
        guard case .ready = s.phase else { Issue.record("phase \(s.phase)"); return }
        #expect(await until { if case .failed = s.phase { true } else { false } })
        guard case .failed(let msg) = s.phase else { return }
        #expect(msg.contains("exit code 3"))
        #expect(msg.contains("fake valmiki on"))
        s.serverLaunch = { st in py(fakeValmiki, [String(st.port), "0"]) }
        await s.start()
        guard case .ready = s.phase else { Issue.record("phase \(s.phase)"); return }
        s.stop()
    }

    @Test func aServerThatNeverStartsFails() async throws {
        let s = fake(die: -1)
        await s.start()
        guard case .failed(let msg) = s.phase else { Issue.record("phase \(s.phase)"); return }
        #expect(msg.hasPrefix("The valmiki server did not start."))
    }

    @Test func noUVShowsTheInstallStep() async throws {
        let pin = tempDir()
        try "[project]\nname='x'\n".write(to: pin.appending(path: "pyproject.toml"), atomically: true, encoding: .utf8)
        try "".write(to: pin.appending(path: "uv.lock"), atomically: true, encoding: .utf8)
        let s = Supervisor(paths: tempPaths(), pin: pin, settings: ServerSettings(port: freePort()))
        s.findUV = { nil }
        await s.start()
        #expect(s.phase == .needsUV)
    }
}
