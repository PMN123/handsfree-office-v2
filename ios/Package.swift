// swift-tools-version: 6.2
import PackageDescription

// Run protocol and signal-processing checks without booting a simulator.
let package = Package(
    name: "HandsFreeController",
    platforms: [.macOS(.v14), .iOS(.v17)],
    targets: [
        .target(name: "ControllerCore", path: "HandsFreeOffice/Core"),
        .testTarget(name: "ControllerCoreTests", dependencies: ["ControllerCore"])
    ]
)
