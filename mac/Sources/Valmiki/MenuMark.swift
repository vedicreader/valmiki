import AppKit

/// The menu bar mark. It stays while the app runs, also with no window, so it is the way back to the window and to Quit.
/// Its menu has the state line, Open Valmiki, Copy Phone Link, Open at Login, Settings and Quit Valmiki.
@MainActor
final class MenuMark: NSObject, NSMenuDelegate {
    var item: NSStatusItem?
    var status: () -> String = { "" }
    var phoneLinkReady: () -> Bool = { false }
    var loginOn: () -> Bool = { false }
    var onOpen: (() -> Void)?
    var onCopyPhoneLink: (() -> Void)?
    var onLogin: (() -> Void)?
    var onSettings: (() -> Void)?
    var onQuit: (() -> Void)?

    func install() {
        guard item == nil else { return }
        let i = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        let img = NSImage(systemSymbolName: "bubble.left.and.text.bubble.right", accessibilityDescription: "Valmiki")
        img?.isTemplate = true
        i.button?.image = img
        i.button?.toolTip = "Valmiki"
        let m = NSMenu()
        m.delegate = self
        i.menu = m
        item = i
    }

    // the menu is made each time it opens, so it always says the state of now
    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        let line = NSMenuItem(title: status(), action: nil, keyEquivalent: "")
        line.isEnabled = false
        menu.addItem(line)
        menu.addItem(.separator())
        add(menu, "Open Valmiki", #selector(open))
        let phone = add(menu, "Copy Phone Link", phoneLinkReady() ? #selector(copyPhoneLink) : nil)
        if !phoneLinkReady() { phone.toolTip = "Set an address that a phone can reach, such as this Mac's Tailscale address, in Settings." }
        menu.addItem(.separator())
        add(menu, "Open at Login", #selector(login)).state = loginOn() ? .on : .off
        add(menu, "Settings…", #selector(settings))
        menu.addItem(.separator())
        add(menu, "Quit Valmiki", #selector(quit))
    }

    @discardableResult private func add(_ menu: NSMenu, _ title: String, _ action: Selector?) -> NSMenuItem {
        let mi = NSMenuItem(title: title, action: action, keyEquivalent: "")
        mi.target = self
        mi.isEnabled = action != nil
        menu.addItem(mi)
        return mi
    }

    @objc func open() { onOpen?() }
    @objc func copyPhoneLink() { onCopyPhoneLink?() }
    @objc func login() { onLogin?() }
    @objc func settings() { onSettings?() }
    @objc func quit() { onQuit?() }
}
