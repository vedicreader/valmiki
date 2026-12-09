import AppKit
import WebKit
import ValmikiCore

/// The web view on the server. It gives the microphone only to the server's own origin, and it opens other links in
/// the default browser.
@MainActor
final class WebController: NSObject, WKUIDelegate, WKNavigationDelegate {
    let view: WKWebView
    var base: URL?

    override init() {
        let c = WKWebViewConfiguration()
        c.websiteDataStore = .default()   // keeps the pairing cookie between launches
        let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0"
        c.applicationNameForUserAgent = "ValmikiMac/\(version)"
        view = WKWebView(frame: .zero, configuration: c)
        super.init()
        view.uiDelegate = self
        view.navigationDelegate = self
        view.allowsBackForwardNavigationGestures = true
    }

    func load(_ url: URL) { view.load(URLRequest(url: url)) }
    func back() { if view.canGoBack { view.goBack() } }
    func forward() { if view.canGoForward { view.goForward() } }
    func reload() { view.reload() }

    // the microphone, for voice input: only the server's origin gets it
    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin, initiatedByFrame frame: WKFrameInfo,
                 type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        let ok = type == .microphone && Pairing.isServer(scheme: origin.protocol, host: origin.host, port: origin.port, base: base)
        decisionHandler(ok ? .grant : .deny)
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
        guard let u = action.request.url else { return decisionHandler(.cancel) }
        if Pairing.isServer(u, base: base) || ["about", "blob", "data"].contains(u.scheme ?? "") {
            return decisionHandler(.allow)
        }
        NSWorkspace.shared.open(u)
        decisionHandler(.cancel)
    }

    // target=_blank: a server page opens here, other pages open in the browser
    func webView(_ webView: WKWebView, createWebViewWith c: WKWebViewConfiguration, for action: WKNavigationAction,
                 windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = action.request.url {
            if Pairing.isServer(u, base: base) { view.load(URLRequest(url: u)) } else { NSWorkspace.shared.open(u) }
        }
        return nil
    }

    // the page's confirm() asks before it unpairs or deletes; WKWebView shows nothing without this
    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert()
        a.messageText = message
        a.addButton(withTitle: "OK")
        a.addButton(withTitle: "Cancel")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping () -> Void) {
        let a = NSAlert()
        a.messageText = message
        a.runModal()
        completionHandler()
    }
}
