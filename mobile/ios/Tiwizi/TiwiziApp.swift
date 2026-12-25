// Tiwizi for iPhone and iPad: opens your Tiwizi hub's dashboard.
//
// First run asks for the hub's address and the 6-digit pairing code the hub shows
// (Connections > Connect a computer > Phone). The code is traded for the hub token once;
// the token is kept in the iOS Keychain.

import Security
import SwiftUI
import UIKit
import WebKit

@main
struct TiwiziApp: App {
    @StateObject private var hub = Hub()

    var body: some Scene {
        WindowGroup {
            Group {
                if hub.connected { DashboardScreen() } else { ConnectScreen() }
            }
            .environmentObject(hub)
            .tint(Brand.green)
        }
    }
}

enum Brand {
    static let green = Color(red: 23 / 255, green: 61 / 255, blue: 53 / 255)
    static let cream = Color(red: 248 / 255, green: 245 / 255, blue: 237 / 255)
}

// MARK: - Hub address and token

@MainActor
final class Hub: ObservableObject {
    @Published var address: String = UserDefaults.standard.string(forKey: "hub") ?? ""
    @Published var token: String = Keychain.load() ?? ""
    @Published var offline = false

    var connected: Bool { !address.isEmpty && !token.isEmpty }

    /// "192.168.1.20" -> "http://192.168.1.20:8765"; keeps any scheme or port you typed.
    static func normalize(_ raw: String) -> String {
        var s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        while s.hasSuffix("/") { s.removeLast() }
        if s.isEmpty { return s }
        if !s.hasPrefix("http://") && !s.hasPrefix("https://") { s = "http://" + s }
        if var parts = URLComponents(string: s), parts.port == nil, parts.scheme == "http" {
            parts.port = 8765
            s = parts.string ?? s
        }
        return s
    }

    func connect(address raw: String, code raw2: String) async throws {
        let base = Hub.normalize(raw)
        let code = raw2.trimmingCharacters(in: .whitespacesAndNewlines)
        guard URL(string: base) != nil, !code.isEmpty else { throw HubError("Enter the hub address and the pairing code.") }
        let isCode = code.count <= 12 && code.filter { !$0.isWhitespace }.allSatisfy(\.isNumber)
        let token = isCode ? try await pair(base, code) : try await check(base, code)
        Keychain.save(token)
        UserDefaults.standard.set(base, forKey: "hub")
        self.address = base
        self.token = token
        self.offline = false
    }

    func forget() {
        token = ""
        Keychain.delete()
        offline = false
    }

    private func pair(_ base: String, _ code: String) async throws -> String {
        var req = URLRequest(url: URL(string: base + "/api/pair")!, timeoutInterval: 15)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try JSONSerialization.data(withJSONObject: ["code": code, "name": "Tiwizi on \(UIDevice.current.name)"])
        let (data, status) = try await send(req, base)
        if status == 403 { throw HubError("That code is wrong or has expired. Get a new one on the hub.") }
        let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
        guard status < 400, let token = json?["token"] as? String else {
            throw HubError((json?["detail"] as? String) ?? "The hub refused the code (\(status)).")
        }
        return token
    }

    private func check(_ base: String, _ token: String) async throws -> String {
        var req = URLRequest(url: URL(string: base + "/api/status")!, timeoutInterval: 15)
        req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        let (_, status) = try await send(req, base)
        if status == 401 || status == 403 { throw HubError("The hub didn't accept that token.") }
        return token
    }

    private func send(_ req: URLRequest, _ base: String) async throws -> (Data, Int) {
        do {
            let (data, resp) = try await URLSession.shared.data(for: req)
            return (data, (resp as? HTTPURLResponse)?.statusCode ?? 0)
        } catch {
            throw HubError("Couldn't reach the hub at \(base). Is this iPhone on the same Wi-Fi (or Tailscale)?")
        }
    }
}

struct HubError: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

enum Keychain {
    private static let query: [String: Any] = [
        kSecClass as String: kSecClassGenericPassword,
        kSecAttrService as String: "com.baguixgroup.tiwizi",
        kSecAttrAccount as String: "hub-token",
    ]

    static func save(_ value: String) {
        delete()
        var q = query
        q[kSecValueData as String] = Data(value.utf8)
        q[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        SecItemAdd(q as CFDictionary, nil)
    }

    static func load() -> String? {
        var q = query
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: AnyObject?
        guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess, let data = out as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    static func delete() { SecItemDelete(query as CFDictionary) }
}

// MARK: - Connect screen

struct ConnectScreen: View {
    @EnvironmentObject var hub: Hub
    @State private var address = ""
    @State private var code = ""
    @State private var error: String?
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Text("On a computer, open Tiwizi, go to Connections, then Connect a computer, and choose Phone. It shows the address and a 6-digit pairing code.")
                        .font(.callout).foregroundStyle(.secondary)
                }
                Section("Hub address") {
                    TextField("192.168.1.20:8765", text: $address)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                }
                Section("Pairing code") {
                    TextField("123456 (or paste the hub token)", text: $code)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                }
                if let error { Section { Text(error).foregroundStyle(.red) } }
                Section {
                    Button(action: connect) {
                        HStack { Spacer(); if busy { ProgressView() } else { Text("Connect").bold() }; Spacer() }
                    }
                    .disabled(busy)
                }
            }
            .navigationTitle("Connect to your hub")
        }
        .onAppear { address = hub.address.replacingOccurrences(of: "http://", with: "") }
    }

    private func connect() {
        busy = true
        error = nil
        Task {
            do { try await hub.connect(address: address, code: code) } catch { self.error = error.localizedDescription }
            busy = false
        }
    }
}

// MARK: - Dashboard

struct DashboardScreen: View {
    @EnvironmentObject var hub: Hub
    @State private var reload = 0

    var body: some View {
        ZStack {
            Brand.cream.ignoresSafeArea()
            if hub.offline {
                VStack(spacing: 14) {
                    Text("Can't reach your hub").font(.title2.bold()).foregroundStyle(Brand.green)
                    Text("Tiwizi couldn't open \(hub.address). Check that the hub computer is on and that this iPhone is on the same Wi-Fi (or Tailscale).")
                        .multilineTextAlignment(.center).foregroundStyle(.secondary)
                    Button("Try again") { hub.offline = false; reload += 1 }.buttonStyle(.borderedProminent)
                    Button("Connect to a different hub") { hub.forget() }
                }
                .padding(28)
            } else {
                WebDashboard(base: hub.address, token: hub.token, onOffline: { hub.offline = true }).id(reload)
            }
        }
    }
}

struct WebDashboard: UIViewRepresentable {
    let base: String
    let token: String
    let onOffline: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .default()
        config.allowsInlineMediaPlayback = true
        let web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = context.coordinator
        web.uiDelegate = context.coordinator
        web.allowsBackForwardNavigationGestures = true
        web.customUserAgent = nil
        web.isOpaque = false
        web.backgroundColor = UIColor(Brand.cream)
        var parts = URLComponents(string: base + "/")!
        parts.queryItems = [URLQueryItem(name: "token", value: token)]
        web.load(URLRequest(url: parts.url!))
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {}

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
        let parent: WebDashboard
        private var files: [WKDownload: URL] = [:]

        init(_ parent: WebDashboard) { self.parent = parent }

        private var hubHost: String? { URL(string: parent.base)?.host?.lowercased() }

        private func isHub(_ url: URL?) -> Bool { url?.host?.lowercased() == hubHost }

        // Links to ChatGPT, Grok, docs or share pages open in Safari or their apps.
        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard let url = action.request.url else { return decisionHandler(.allow) }
            if action.shouldPerformDownload { return decisionHandler(.download) }
            if isHub(url) || url.scheme == "about" || url.scheme == "blob" || url.scheme == "data" { return decisionHandler(.allow) }
            UIApplication.shared.open(url)
            decisionHandler(.cancel)
        }

        // Exported answers (PDF, Word, Markdown) download instead of replacing the dashboard.
        func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                     decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
            let http = response.response as? HTTPURLResponse
            let disposition = (http?.value(forHTTPHeaderField: "Content-Disposition") ?? "").lowercased()
            decisionHandler(disposition.hasPrefix("attachment") || !response.canShowMIMEType ? .download : .allow)
        }

        func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) { download.delegate = self }
        func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) { download.delegate = self }

        // target=_blank
        func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                     for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
            if let url = action.request.url {
                if isHub(url) { webView.load(action.request) } else { UIApplication.shared.open(url) }
            }
            return nil
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
            let code = (error as NSError).code
            if code != NSURLErrorCancelled && code != 102 /* frame load interrupted: a download */ { parent.onOffline() }
        }

        // JavaScript alert / confirm, used by a few dashboard buttons.
        func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
            present(message, cancel: false) { _ in completionHandler() }
        }

        func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
            present(message, cancel: true, completionHandler)
        }

        private func present(_ message: String, cancel: Bool, _ done: @escaping (Bool) -> Void) {
            let alert = UIAlertController(title: nil, message: message, preferredStyle: .alert)
            if cancel { alert.addAction(UIAlertAction(title: "Cancel", style: .cancel) { _ in done(false) }) }
            alert.addAction(UIAlertAction(title: "OK", style: .default) { _ in done(true) })
            guard let top = Coordinator.topController() else { return done(false) }
            top.present(alert, animated: true)
        }

        // MARK: downloads -> share sheet (Save to Files, AirDrop, Mail…)

        func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                      suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
            let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
            try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            let url = dir.appendingPathComponent(suggestedFilename)
            files[download] = url
            completionHandler(url)
        }

        func downloadDidFinish(_ download: WKDownload) {
            guard let url = files.removeValue(forKey: download), let top = Coordinator.topController() else { return }
            let sheet = UIActivityViewController(activityItems: [url], applicationActivities: nil)
            sheet.popoverPresentationController?.sourceView = top.view
            sheet.popoverPresentationController?.sourceRect = CGRect(x: top.view.bounds.midX, y: top.view.bounds.midY, width: 1, height: 1)
            top.present(sheet, animated: true)
        }

        func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
            files.removeValue(forKey: download)
        }

        static func topController() -> UIViewController? {
            let scene = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first
            var top = scene?.windows.first(where: \.isKeyWindow)?.rootViewController
            while let next = top?.presentedViewController { top = next }
            return top
        }
    }
}
