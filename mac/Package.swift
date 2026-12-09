// swift-tools-version: 6.2
import PackageDescription

let v5: [SwiftSetting] = [.swiftLanguageMode(.v5)]

let package = Package(
    name: "Valmiki",
    platforms: [.macOS(.v26)],
    targets: [
        // the supervisor logic, without AppKit: paths, port, health wait, lock stamp, child environment, pairing links
        .target(name: "ValmikiCore", swiftSettings: v5),
        .executableTarget(name: "Valmiki", dependencies: ["ValmikiCore"], swiftSettings: v5),
        .testTarget(name: "ValmikiCoreTests", dependencies: ["ValmikiCore"], swiftSettings: v5),
    ]
)
