import Foundation
import Darwin

/// The loopback address that the window uses, and the check that a port is free.
public enum Port {
    public static let host = "127.0.0.1"

    public static func base(_ port: Int, host: String = Port.host) -> URL { URL(string: "http://\(host):\(port)/")! }

    /// true when a TCP socket can bind `port` on `host` now. It sets SO_REUSEADDR, as uvicorn does, so the closed
    /// connections of a server that just stopped do not make the port look busy.
    public static func isFree(_ port: Int, host: String = Port.host) -> Bool {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        guard fd >= 0 else { return false }
        defer { close(fd) }
        var one: Int32 = 1
        setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, socklen_t(MemoryLayout<Int32>.size))
        var addr = sockaddr_in()
        addr.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = in_port_t(UInt16(port).bigEndian)
        addr.sin_addr.s_addr = inet_addr(host)
        let size = socklen_t(MemoryLayout<sockaddr_in>.size)
        return withUnsafeMutablePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(fd, $0, size) }
        } == 0
    }
}
