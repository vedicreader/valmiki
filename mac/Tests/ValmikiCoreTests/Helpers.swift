import Foundation
import Darwin
@testable import ValmikiCore

/// a new empty folder for one test
func tempDir() -> URL {
    let u = FileManager.default.temporaryDirectory.appending(path: "valmiki-tests-\(UUID().uuidString)")
    try! FileManager.default.createDirectory(at: u, withIntermediateDirectories: true)
    return u
}

func tempPaths() -> Paths {
    let d = tempDir()
    return Paths(support: d.appending(path: "support"), caches: d.appending(path: "caches"))
}

/// a port that is free now: bind port 0 on the loopback address and read what the system gave
func freePort() -> Int {
    let fd = socket(AF_INET, SOCK_STREAM, 0)
    defer { close(fd) }
    var a = sockaddr_in()
    a.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
    a.sin_family = sa_family_t(AF_INET)
    a.sin_addr.s_addr = inet_addr("127.0.0.1")
    var len = socklen_t(MemoryLayout<sockaddr_in>.size)
    _ = withUnsafeMutablePointer(to: &a) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(fd, $0, len) } }
    _ = withUnsafeMutablePointer(to: &a) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { getsockname(fd, $0, &len) } }
    return Int(UInt16(bigEndian: a.sin_port))
}

/// The system Python runs a small HTTP server in place of valmiki. Arguments: the port, then the seconds before it
/// stops with exit code 3 (0: never; less than 0: stop at once with exit code 2).
let fakeValmiki = """
import sys, os, threading, http.server
port, die = int(sys.argv[1]), float(sys.argv[2])
if die < 0: sys.exit(2)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        b = b'{"ok": true}' if self.path == '/api/health' else b'{}'
        self.send_response(200); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
if die > 0: threading.Timer(die, lambda: os._exit(3)).start()
print('fake valmiki on', port, flush=True)
http.server.HTTPServer(('127.0.0.1', port), H).serve_forever()
"""
let python = URL(fileURLWithPath: "/usr/bin/python3")

func py(_ code: String, _ args: [String] = []) -> Launch {
    Launch(executable: python, args: ["-c", code] + args, env: ["PATH": "/usr/bin:/bin"])
}

@MainActor func until(_ seconds: Double = 15, _ cond: () -> Bool) async -> Bool {
    let end = Date().addingTimeInterval(seconds)
    while Date() < end {
        if cond() { return true }
        try? await Task.sleep(for: .milliseconds(50))
    }
    return cond()
}
