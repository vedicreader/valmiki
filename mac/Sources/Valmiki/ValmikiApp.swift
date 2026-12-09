import SwiftUI
import AppKit
import ValmikiCore

@main
struct ValmikiApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var delegate
    let model = AppModel.shared

    var body: some Scene {
        Window("Valmiki", id: "main") {
            MainView(model: model)
                .frame(minWidth: 420, minHeight: 520)
                .background(WindowOpener())   // the Dock icon and the menu bar mark open this window again
        }
        .defaultSize(width: 900, height: 800)
        .commands {
            CommandMenu("Go") {
                Button("Back") { model.web.back() }.keyboardShortcut("[")
                Button("Forward") { model.web.forward() }.keyboardShortcut("]")
                Button("Reload") { model.web.reload() }.keyboardShortcut("r")
            }
        }
        Settings {
            SettingsView(model: model)
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ n: Notification) {
        MainActor.assumeIsolated { AppModel.shared.launch() }
    }

    /// as Abhyasa: the app runs until you quit it. Closing the window leaves the menu bar mark and the server running
    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { Life.quitOnLastWindow }

    /// a click on the Dock icon with no window open: the main window opens again
    func applicationShouldHandleReopen(_ app: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if Life.reopen(visibleWindows: hasVisibleWindows) { MainActor.assumeIsolated { AppModel.shared.showWindow() } }
        return true
    }

    func applicationWillTerminate(_ n: Notification) {
        MainActor.assumeIsolated { AppModel.shared.quit() }
    }
}

/// Keeps SwiftUI's `openWindow` for code outside a view: the menu bar mark and the Dock call it.
struct WindowOpener: View {
    @Environment(\.openWindow) private var openWindow
    var body: some View {
        Color.clear.onAppear { AppModel.shared.openMain = { [openWindow] in openWindow(id: "main") } }
    }
}
