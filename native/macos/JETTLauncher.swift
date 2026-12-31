import AppKit
import AVFoundation
import Foundation
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKScriptMessageHandler, WKScriptMessageHandlerWithReply {
    private var window: NSWindow!
    private var setupView: NSView!
    private var webView: WKWebView!
    private var statusLabel: NSTextField!
    private var detailLabel: NSTextField!
    private var progressIndicator: NSProgressIndicator!
    private var logTextView: NSTextView!
    private var openButton: NSButton!
    private var retryButton: NSButton!
    private var serverProcess: Process?
    private var setupProcess: Process?
    private var currentAddress = "http://127.0.0.1:8765/"
    private var serviceWasReady = false
    private var isTerminating = false
    private var preparingToLeave = false
    private var currentLanguage = "zh"
    private var fontScale: CGFloat = 1
    private var preferenceButtons: [(NSButton, String)] = []
    private var preferenceLabels: [(NSTextField, String)] = []
    private lazy var translations: [String: [String: String]] = {
        let path = appRoot.appendingPathComponent("assets/locales.json")
        guard let data = try? Data(contentsOf: path),
              let value = try? JSONSerialization.jsonObject(with: data) as? [String: [String: String]] else { return [:] }
        return value
    }()

    private func localized(_ source: String) -> String {
        if let exact = translations[source]?[currentLanguage] { return exact }
        let keys = translations.keys.filter { $0.count >= 2 }.sorted { $0.count > $1.count }
        guard let expression = try? NSRegularExpression(pattern: keys.map(NSRegularExpression.escapedPattern(for:)).joined(separator: "|")) else { return source }
        let nsSource = source as NSString
        var result = source
        for match in expression.matches(in: source, range: NSRange(location: 0, length: nsSource.length)).reversed() {
            let key = nsSource.substring(with: match.range)
            if let range = Range(match.range, in: result), let translated = translations[key]?[currentLanguage] { result.replaceSubrange(range, with: translated) }
        }
        return result
    }

    private func refreshMenuLanguage(_ menu: NSMenu?) {
        guard let menu else { return }
        for item in menu.items where !item.isSeparatorItem {
            let source = item.representedObject as? String ?? item.title
            item.representedObject = source
            item.title = localized(source)
            refreshMenuLanguage(item.submenu)
        }
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == "jettPreferences", let body = message.body as? [String: Any],
              let language = body["language"] as? String, translations["设置"]?[language] != nil else { return }
        currentLanguage = language
        refreshMenuLanguage(NSApp.mainMenu)
        if let theme = body["theme"] as? String { window.appearance = NSAppearance(named: theme == "dark" ? .darkAqua : .aqua) }
        let oldScale = fontScale
        if let scale = body["font_scale"] as? Double { fontScale = CGFloat(min(1.30, max(0.85, scale))) }
        for (button, source) in preferenceButtons {
            button.title = localized(source)
            button.font = NSFont.systemFont(ofSize: 13 * fontScale)
        }
        for (label, source) in preferenceLabels {
            label.stringValue = localized(source)
            if let font = label.font { label.font = NSFont.systemFont(ofSize: font.pointSize / oldScale * fontScale, weight: source == "JETT DATA" ? .bold : .regular) }
        }
        statusLabel?.font = NSFont.systemFont(ofSize: 17 * fontScale, weight: .semibold)
        detailLabel?.font = NSFont.systemFont(ofSize: 13 * fontScale)
        logTextView?.font = NSFont.monospacedSystemFont(ofSize: 11.5 * fontScale, weight: .regular)
    }

    func userContentController(
        _ userContentController: WKUserContentController,
        didReceive message: WKScriptMessage,
        replyHandler: @escaping (Any?, String?) -> Void
    ) {
        let origin = message.frameInfo.securityOrigin
        guard message.name == "jettLivePermissions", serviceWasReady,
              message.webView === webView, message.frameInfo.isMainFrame,
              origin.protocol == "http", origin.host == "127.0.0.1",
              origin.port == URL(string: currentAddress)?.port,
              let body = message.body as? [String: Any], let audio = body["audio"] as? Bool else {
            replyHandler(nil, "请从 JETT DATA 的比赛录入页开始录制。")
            return
        }
        // Resolve consent before launching FFmpeg, which may otherwise open a
        // camera before the user has responded to the macOS privacy prompt.
        Task { @MainActor in
            guard await AVCaptureDevice.requestAccess(for: .video) else {
                replyHandler(nil, self.localized("请在系统设置的“隐私与安全性”中允许 JETT DATA 使用相机。"))
                return
            }
            if audio, !(await AVCaptureDevice.requestAccess(for: .audio)) {
                replyHandler(nil, self.localized("请在系统设置中允许 JETT DATA 使用麦克风，或选择不录音。"))
                return
            }
            replyHandler(true, nil)
        }
    }

    private lazy var appRoot: URL = {
        guard let resources = Bundle.main.resourceURL else {
            return URL(fileURLWithPath: "")
        }
        return resources.appendingPathComponent("JETTApp", isDirectory: true)
    }()

    private lazy var supportRoot: URL = {
        if let configured = ProcessInfo.processInfo.environment["JETT_SUPPORT_ROOT"]?
            .trimmingCharacters(in: .whitespacesAndNewlines),
           !configured.isEmpty {
            return URL(fileURLWithPath: configured, isDirectory: true)
        }
        return FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/JETT篮球桌面软件", isDirectory: true)
    }()

    private lazy var dataRoot: URL = {
        if let configured = ProcessInfo.processInfo.environment["JETT_DATA_ROOT"]?
            .trimmingCharacters(in: .whitespacesAndNewlines),
           !configured.isEmpty {
            return URL(fileURLWithPath: configured, isDirectory: true)
        }
        return FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Documents/JETT比赛数据", isDirectory: true)
    }()

    private var runtimeRoot: URL {
        supportRoot.appendingPathComponent("runtime", isDirectory: true)
    }

    private var runtimePython: URL {
        runtimeRoot.appendingPathComponent("python/bin/python3")
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        if let data = try? Data(contentsOf: supportRoot.appendingPathComponent("settings.json")),
           let saved = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            currentLanguage = saved["language"] as? String ?? "zh"
            fontScale = CGFloat(saved["font_scale"] as? Double ?? 1)
        }
        buildMainMenu()
        refreshMenuLanguage(NSApp.mainMenu)
        buildWindow()
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)
        beginLaunch()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false
    }

    // Avoid leaving an active camera hidden behind the library or closing the
    // last window before the recorder's debounced save has reached the server.
    private func prepareToLeave(_ completion: @escaping (Bool) -> Void) {
        guard !preparingToLeave else { completion(false); return }
        preparingToLeave = true
        let script = """
            if (window.JETTLive?.busy) return 'live';
            const pending = window.JETTRecordModel?.flush() ?? window.JETTNativeFlush?.();
            if (pending) {
                await Promise.race([pending, new Promise((_, reject) =>
                    setTimeout(() => reject(new Error('timeout')), 8000))]);
            }
            return window.JETTLive?.busy ? 'live' : 'ready';
            """
        webView.callAsyncJavaScript(script, arguments: [:], in: nil, in: .page) { [weak self] result in
            guard let self else { completion(true); return }
            self.preparingToLeave = false
            if case .success(let value) = result, value as? String == "ready" {
                completion(true)
                return
            }
            self.window.makeKeyAndOrderFront(nil)
            let alert = NSAlert()
            if case .success = result {
                alert.messageText = self.localized("现场录像进行中，请先停止录像。")
            } else {
                alert.messageText = self.localized("保存失败，请重试。")
                alert.addButton(withTitle: self.localized("取消"))
                alert.addButton(withTitle: self.localized("继续"))
                if alert.runModal() == .alertSecondButtonReturn { completion(true); return }
                completion(false)
                return
            }
            alert.runModal()
            completion(false)
        }
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        guard serviceWasReady, !isTerminating else { return true }
        prepareToLeave { allowed in if allowed { sender.orderOut(nil) } }
        return false
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard serviceWasReady, !isTerminating else { return .terminateNow }
        guard !preparingToLeave else { return .terminateCancel }
        prepareToLeave { allowed in sender.reply(toApplicationShouldTerminate: allowed) }
        return .terminateLater
    }

    func applicationShouldHandleReopen(
        _ sender: NSApplication,
        hasVisibleWindows flag: Bool
    ) -> Bool {
        guard let window else { return false }
        window.makeKeyAndOrderFront(nil)
        sender.activate(ignoringOtherApps: true)
        if serviceWasReady {
            showEmbeddedInterface()
        }
        return true
    }

    func applicationWillTerminate(_ notification: Notification) {
        isTerminating = true
        if let process = setupProcess, process.isRunning {
            process.terminate()
        }
        if let process = serverProcess, process.isRunning {
            process.terminate()
        }
    }

    private func buildMainMenu() {
        let mainMenu = NSMenu()
        let applicationMenuItem = NSMenuItem()
        let applicationMenu = NSMenu(title: "JETT DATA")

        let aboutItem = NSMenuItem(
            title: "关于 JETT DATA",
            action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)),
            keyEquivalent: ""
        )
        aboutItem.target = NSApp
        applicationMenu.addItem(aboutItem)
        applicationMenu.addItem(.separator())

        let reloadItem = NSMenuItem(
            title: "重新载入数据系统",
            action: #selector(reloadInterface),
            keyEquivalent: "r"
        )
        reloadItem.target = self
        applicationMenu.addItem(reloadItem)
        applicationMenu.addItem(.separator())

        let hideItem = NSMenuItem(
            title: "隐藏 JETT DATA",
            action: #selector(NSApplication.hide(_:)),
            keyEquivalent: "h"
        )
        hideItem.target = NSApp
        applicationMenu.addItem(hideItem)

        let hideOthersItem = NSMenuItem(
            title: "隐藏其他",
            action: #selector(NSApplication.hideOtherApplications(_:)),
            keyEquivalent: "h"
        )
        hideOthersItem.keyEquivalentModifierMask = [.command, .option]
        hideOthersItem.target = NSApp
        applicationMenu.addItem(hideOthersItem)
        applicationMenu.addItem(.separator())

        let quitItem = NSMenuItem(
            title: "退出 JETT DATA",
            action: #selector(NSApplication.terminate(_:)),
            keyEquivalent: "q"
        )
        quitItem.target = NSApp
        applicationMenu.addItem(quitItem)

        applicationMenuItem.title = "JETT DATA"
        applicationMenuItem.submenu = applicationMenu
        mainMenu.addItem(applicationMenuItem)
        NSApp.mainMenu = mainMenu
    }

    private func buildWindow() {
        let contentRect = NSRect(x: 0, y: 0, width: 760, height: 560)
        window = NSWindow(
            contentRect: contentRect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.center()
        // Closing the last window keeps this app running. Retain the window and
        // its recording view for the next Dock reopen instead of releasing it.
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.title = "JETT DATA"
        window.minSize = NSSize(width: 680, height: 500)

        let rootView = NSView()
        rootView.translatesAutoresizingMaskIntoConstraints = false
        window.contentView = rootView

        setupView = NSView()
        setupView.translatesAutoresizingMaskIntoConstraints = false
        rootView.addSubview(setupView)

        let webConfiguration = WKWebViewConfiguration()
        webConfiguration.websiteDataStore = .default()
        webConfiguration.userContentController.add(self, name: "jettPreferences")
        webConfiguration.userContentController.addScriptMessageHandler(
            self, contentWorld: .page, name: "jettLivePermissions"
        )
        webView = WKWebView(frame: .zero, configuration: webConfiguration)
        webView.translatesAutoresizingMaskIntoConstraints = false
        webView.navigationDelegate = self
        webView.allowsMagnification = true
        webView.customUserAgent = "JETT-DATA/1.1.0"
        webView.isHidden = true
        rootView.addSubview(webView)

        NSLayoutConstraint.activate([
            setupView.topAnchor.constraint(equalTo: rootView.topAnchor),
            setupView.leadingAnchor.constraint(equalTo: rootView.leadingAnchor),
            setupView.trailingAnchor.constraint(equalTo: rootView.trailingAnchor),
            setupView.bottomAnchor.constraint(equalTo: rootView.bottomAnchor),
            webView.topAnchor.constraint(equalTo: rootView.topAnchor),
            webView.leadingAnchor.constraint(equalTo: rootView.leadingAnchor),
            webView.trailingAnchor.constraint(equalTo: rootView.trailingAnchor),
            webView.bottomAnchor.constraint(equalTo: rootView.bottomAnchor),
        ])

        let content = setupView!

        let title = NSTextField(labelWithString: localized("JETT DATA"))
        title.font = NSFont.systemFont(ofSize: 28 * fontScale, weight: .bold)
        title.textColor = NSColor.labelColor

        let subtitle = NSTextField(labelWithString: localized("记录比赛、管理视频，并一键生成数据表、图片和集锦"))
        subtitle.font = NSFont.systemFont(ofSize: 14 * fontScale, weight: .regular)
        subtitle.textColor = NSColor.secondaryLabelColor
        preferenceLabels = [(title, "JETT DATA"), (subtitle, "记录比赛、管理视频，并一键生成数据表、图片和集锦")]

        statusLabel = NSTextField(labelWithString: localized("正在检查运行环境…"))
        statusLabel.font = NSFont.systemFont(ofSize: 17 * fontScale, weight: .semibold)
        statusLabel.textColor = NSColor.labelColor

        detailLabel = NSTextField(labelWithString: localized("首次启动可能需要下载运行组件。"))
        detailLabel.font = NSFont.systemFont(ofSize: 13 * fontScale)
        detailLabel.textColor = NSColor.secondaryLabelColor
        detailLabel.lineBreakMode = .byWordWrapping
        detailLabel.maximumNumberOfLines = 2

        progressIndicator = NSProgressIndicator()
        progressIndicator.style = .spinning
        progressIndicator.controlSize = .small
        progressIndicator.isIndeterminate = true
        progressIndicator.startAnimation(nil)

        let statusStack = NSStackView(views: [progressIndicator, statusLabel])
        statusStack.orientation = .horizontal
        statusStack.alignment = .centerY
        statusStack.spacing = 10

        openButton = NSButton(title: localized("进入数据系统"), target: self, action: #selector(openInterface))
        openButton.bezelStyle = .rounded
        openButton.keyEquivalent = "\r"
        openButton.isEnabled = false

        let dataButton = NSButton(title: localized("打开比赛数据"), target: self, action: #selector(openDataFolder))
        dataButton.bezelStyle = .rounded

        let logButton = NSButton(title: localized("打开运行日志"), target: self, action: #selector(openLogFolder))
        logButton.bezelStyle = .rounded

        retryButton = NSButton(title: localized("重新准备环境"), target: self, action: #selector(retryLaunch))
        retryButton.bezelStyle = .rounded
        retryButton.isHidden = true
        preferenceButtons = [(openButton, "进入数据系统"), (dataButton, "打开比赛数据"), (logButton, "打开运行日志"), (retryButton, "重新准备环境")]
        for (button, _) in preferenceButtons { button.font = NSFont.systemFont(ofSize: 13 * fontScale) }

        let buttonStack = NSStackView(views: [openButton, dataButton, logButton, retryButton])
        buttonStack.orientation = .horizontal
        buttonStack.alignment = .centerY
        buttonStack.spacing = 10

        logTextView = NSTextView()
        logTextView.isEditable = false
        logTextView.isSelectable = true
        logTextView.font = NSFont.monospacedSystemFont(ofSize: 11.5 * fontScale, weight: .regular)
        logTextView.textColor = NSColor.secondaryLabelColor
        logTextView.backgroundColor = NSColor.textBackgroundColor
        logTextView.string = "JETT 启动日志\n"

        let scrollView = NSScrollView()
        scrollView.hasVerticalScroller = true
        scrollView.borderType = .bezelBorder
        scrollView.documentView = logTextView

        let arrangedViews: [NSView] = [
            title,
            subtitle,
            statusStack,
            detailLabel,
            buttonStack,
            scrollView,
        ]
        for view in arrangedViews {
            view.translatesAutoresizingMaskIntoConstraints = false
            content.addSubview(view)
        }

        NSLayoutConstraint.activate([
            title.topAnchor.constraint(equalTo: content.topAnchor, constant: 28),
            title.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 30),
            title.trailingAnchor.constraint(lessThanOrEqualTo: content.trailingAnchor, constant: -30),

            subtitle.topAnchor.constraint(equalTo: title.bottomAnchor, constant: 5),
            subtitle.leadingAnchor.constraint(equalTo: title.leadingAnchor),
            subtitle.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -30),

            statusStack.topAnchor.constraint(equalTo: subtitle.bottomAnchor, constant: 24),
            statusStack.leadingAnchor.constraint(equalTo: title.leadingAnchor),
            statusStack.trailingAnchor.constraint(lessThanOrEqualTo: content.trailingAnchor, constant: -30),

            detailLabel.topAnchor.constraint(equalTo: statusStack.bottomAnchor, constant: 6),
            detailLabel.leadingAnchor.constraint(equalTo: title.leadingAnchor),
            detailLabel.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -30),

            buttonStack.topAnchor.constraint(equalTo: detailLabel.bottomAnchor, constant: 20),
            buttonStack.leadingAnchor.constraint(equalTo: title.leadingAnchor),
            buttonStack.trailingAnchor.constraint(lessThanOrEqualTo: content.trailingAnchor, constant: -30),

            scrollView.topAnchor.constraint(equalTo: buttonStack.bottomAnchor, constant: 22),
            scrollView.leadingAnchor.constraint(equalTo: title.leadingAnchor),
            scrollView.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -30),
            scrollView.bottomAnchor.constraint(equalTo: content.bottomAnchor, constant: -28),
            scrollView.heightAnchor.constraint(greaterThanOrEqualToConstant: 220)
        ])
    }

    private func beginLaunch() {
        guard FileManager.default.fileExists(atPath: appRoot.appendingPathComponent("desktop_app.py").path) else {
            showFailure("应用文件不完整", detail: "缺少 desktop_app.py，请重新解压完整安装包。")
            return
        }
        prepareLog()
        if runtimeLooksReady() {
            appendLog("已找到 JETT 独立运行环境。\n")
            startServer()
        } else {
            installRuntime()
        }
    }

    private func runtimeLooksReady() -> Bool {
        let fileManager = FileManager.default
        let runtimeVersion = runtimeRoot.appendingPathComponent("runtime-version")
        let pythonReady = fileManager.isExecutableFile(atPath: runtimePython.path)
        let nodeReady = configuredNode().map {
            fileManager.isExecutableFile(atPath: $0)
        } ?? false
        let playwrightCLI = runtimeRoot.appendingPathComponent("node/node_modules/playwright/cli.js")
        let playwrightReady = fileManager.fileExists(atPath: playwrightCLI.path)
        let browserRoot = runtimeRoot.appendingPathComponent("playwright-browsers", isDirectory: true)
        let browserNames = (try? fileManager.contentsOfDirectory(atPath: browserRoot.path)) ?? []
        let browserReady = browserNames.contains { $0.hasPrefix("chromium-") || $0.hasPrefix("chromium_headless_shell-") }
        return fileManager.fileExists(atPath: runtimeVersion.path)
            && pythonReady
            && nodeReady
            && playwrightReady
            && browserReady
    }

    private func installRuntime() {
        guard setupProcess == nil else { return }
        let installer = appRoot.appendingPathComponent("安装JETT运行环境.command")
        guard FileManager.default.fileExists(atPath: installer.path) else {
            showFailure("应用文件不完整", detail: "缺少运行环境安装程序。")
            return
        }

        statusLabel.stringValue = localized("首次运行：正在准备环境")
        detailLabel.stringValue = localized("正在安装表格、图片和视频组件，请保持网络连接。")
        progressIndicator.isHidden = false
        progressIndicator.startAnimation(nil)
        retryButton.isHidden = true
        openButton.isEnabled = false
        appendLog("开始安装 JETT 运行环境…\n")

        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/bin/bash")
        process.arguments = [installer.path, "--no-pause"]
        process.currentDirectoryURL = appRoot
        process.environment = launchEnvironment()
        attachOutput(of: process)
        process.terminationHandler = { [weak self] completed in
            DispatchQueue.main.async {
                guard let self else { return }
                self.setupProcess = nil
                if completed.terminationStatus == 0 && self.runtimeLooksReady() {
                    self.appendLog("运行环境准备完成。\n")
                    self.startServer()
                } else {
                    self.showFailure(
                        "运行环境安装失败",
                        detail: "请检查网络、Python 3.10+、Node.js/npm 和磁盘空间，然后重试。"
                    )
                }
            }
        }

        do {
            try process.run()
            setupProcess = process
        } catch {
            showFailure("无法启动安装程序", detail: error.localizedDescription)
        }
    }

    private func startServer() {
        guard serverProcess == nil else { return }
        guard FileManager.default.isExecutableFile(atPath: runtimePython.path) else {
            showFailure("Python 运行环境不可用", detail: "请点击“重新准备环境”。")
            return
        }

        statusLabel.stringValue = localized("正在启动本地数据系统")
        statusLabel.textColor = NSColor.labelColor
        detailLabel.stringValue = localized("比赛数据默认保存在“文稿/JETT比赛数据”。")
        progressIndicator.isHidden = false
        progressIndicator.startAnimation(nil)
        retryButton.isHidden = true
        appendLog("正在启动 JETT 本地服务…\n")

        let process = Process()
        process.executableURL = runtimePython
        process.arguments = [appRoot.appendingPathComponent("desktop_app.py").path]
        process.currentDirectoryURL = appRoot
        var environment = launchEnvironment()
        environment["PYTHONUNBUFFERED"] = "1"
        environment["JETT_NODE_MODULES"] = runtimeRoot.appendingPathComponent("node/node_modules").path
        environment["PLAYWRIGHT_BROWSERS_PATH"] = runtimeRoot.appendingPathComponent("playwright-browsers").path
        if let node = configuredNode() {
            environment["JETT_NODE"] = node
        }
        process.environment = environment
        attachOutput(of: process)
        process.terminationHandler = { [weak self] completed in
            DispatchQueue.main.async {
                guard let self else { return }
                self.serverProcess = nil
                guard !self.isTerminating else { return }
                // desktop_app.py exits successfully when another JETT service
                // already owns the address. Verify that service before reusing it.
                if completed.terminationReason == .exit && completed.terminationStatus == 0 {
                    self.appendLog("启动进程正常退出，正在确认已有 JETT 服务…\n")
                    self.pollHealth(remainingAttempts: 5)
                } else {
                    self.serviceWasReady = false
                    self.showFailure(
                        "JETT 本地服务已停止",
                        detail: "请查看下方日志，然后点击“重新准备环境”。"
                    )
                }
            }
        }

        do {
            try process.run()
            serverProcess = process
            pollHealth(remainingAttempts: 40)
        } catch {
            showFailure("无法启动 JETT", detail: error.localizedDescription)
        }
    }

    private func attachOutput(of process: Process) {
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        pipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            guard !data.isEmpty, let text = String(data: data, encoding: .utf8) else { return }
            DispatchQueue.main.async {
                self?.appendLog(text)
                self?.captureAddress(from: text)
            }
        }
    }

    private func pollHealth(remainingAttempts: Int) {
        guard remainingAttempts > 0 else {
            if !serviceWasReady {
                showFailure("JETT 启动超时", detail: "本地服务没有在预期时间内响应，请查看日志。")
            }
            return
        }
        guard let url = URL(string: currentAddress + "api/health") else { return }
        var request = URLRequest(url: url)
        request.timeoutInterval = 1.2
        URLSession.shared.dataTask(with: request) { [weak self] data, response, _ in
            let body = data.flatMap {
                (try? JSONSerialization.jsonObject(with: $0)) as? [String: Any]
            }
            let healthy = (response as? HTTPURLResponse)?.statusCode == 200
                && body?["ok"] as? Bool == true
                && body?["app"] as? String == "JETT篮球桌面软件"
            DispatchQueue.main.asyncAfter(deadline: .now() + (healthy ? 0 : 0.7)) {
                guard let self else { return }
                if healthy {
                    self.markReady(detail: "数据系统已在 JETT 应用内打开。")
                } else {
                    self.pollHealth(remainingAttempts: remainingAttempts - 1)
                }
            }
        }.resume()
    }

    private func captureAddress(from text: String) {
        guard let expression = try? NSRegularExpression(pattern: #"http://127\.0\.0\.1:\d+/"#) else { return }
        let range = NSRange(text.startIndex..<text.endIndex, in: text)
        guard let match = expression.firstMatch(in: text, range: range),
              let swiftRange = Range(match.range, in: text) else { return }
        currentAddress = String(text[swiftRange])
    }

    private func markReady(detail: String) {
        serviceWasReady = true
        statusLabel.stringValue = localized("JETT 已准备好")
        statusLabel.textColor = NSColor.labelColor
        detailLabel.stringValue = localized(detail)
        progressIndicator.stopAnimation(nil)
        progressIndicator.isHidden = true
        openButton.isEnabled = true
        retryButton.isHidden = true
        showEmbeddedInterface()
    }

    private func showFailure(_ title: String, detail: String) {
        setupView.isHidden = false
        webView.isHidden = true
        statusLabel.stringValue = localized(title)
        statusLabel.textColor = NSColor.systemRed
        detailLabel.stringValue = localized(detail)
        progressIndicator.stopAnimation(nil)
        progressIndicator.isHidden = true
        retryButton.isHidden = false
        openButton.isEnabled = false
        appendLog("\n\(title)：\(detail)\n")
    }

    private func launchEnvironment() -> [String: String] {
        var environment = ProcessInfo.processInfo.environment
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let pathItems = [
            "\(home)/.local/bin",
            "/Library/Frameworks/Python.framework/Versions/Current/bin",
            "/opt/homebrew/bin",
            "/usr/local/bin",
            "/usr/bin",
            "/bin",
            "/usr/sbin",
            "/sbin"
        ]
        environment["PATH"] = pathItems.joined(separator: ":")
        environment["JETT_SUPPORT_ROOT"] = supportRoot.path
        environment["JETT_DATA_ROOT"] = dataRoot.path
        environment["PYTHONPYCACHEPREFIX"] = supportRoot
            .appendingPathComponent("cache/pycache", isDirectory: true)
            .path
        return environment
    }

    private func configuredNode() -> String? {
        let nodePathFile = runtimeRoot.appendingPathComponent("node.path")
        if let raw = try? String(contentsOf: nodePathFile, encoding: .utf8) {
            let saved = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            if !saved.isEmpty && FileManager.default.isExecutableFile(atPath: saved) {
                return saved
            }
        }
        return findExecutable(named: "node")
    }

    private func findExecutable(named name: String) -> String? {
        let environmentPath = launchEnvironment()["PATH"] ?? ""
        for directory in environmentPath.split(separator: ":") {
            let candidate = URL(fileURLWithPath: String(directory)).appendingPathComponent(name).path
            if FileManager.default.isExecutableFile(atPath: candidate) {
                return candidate
            }
        }
        return nil
    }

    private func prepareLog() {
        try? FileManager.default.createDirectory(at: supportRoot, withIntermediateDirectories: true)
        let header = "\nJETT 应用启动：\(Date())\n"
        appendToLogFile(header)
    }

    private func appendLog(_ text: String) {
        logTextView.textStorage?.append(NSAttributedString(string: localized(text)))
        logTextView.scrollToEndOfDocument(nil)
        appendToLogFile(text)
    }

    private func appendToLogFile(_ text: String) {
        let logURL = supportRoot.appendingPathComponent("app-launcher.log")
        let data = text.data(using: .utf8) ?? Data()
        if !FileManager.default.fileExists(atPath: logURL.path) {
            FileManager.default.createFile(atPath: logURL.path, contents: data)
            return
        }
        guard let handle = try? FileHandle(forWritingTo: logURL) else { return }
        defer { try? handle.close() }
        do {
            try handle.seekToEnd()
            try handle.write(contentsOf: data)
        } catch {
            return
        }
    }

    @objc private func openInterface() {
        showEmbeddedInterface()
    }

    private func showEmbeddedInterface(forceReload: Bool = false) {
        guard serviceWasReady, let url = URL(string: currentAddress) else { return }
        setupView.isHidden = true
        webView.isHidden = false
        window.title = "JETT DATA"
        window.minSize = NSSize(width: 960, height: 640)

        if window.frame.width < 1100 || window.frame.height < 720 {
            let visible = window.screen?.visibleFrame
                ?? NSScreen.main?.visibleFrame
                ?? NSRect(x: 0, y: 0, width: 1280, height: 800)
            let targetWidth = min(1380, visible.width * 0.92)
            let targetHeight = min(900, visible.height * 0.92)
            window.setContentSize(NSSize(width: targetWidth, height: targetHeight))
            window.center()
        }

        if forceReload || webView.url == nil {
            let request = URLRequest(
                url: url,
                cachePolicy: .reloadIgnoringLocalAndRemoteCacheData,
                timeoutInterval: 15
            )
            webView.load(request)
        }
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        window.makeFirstResponder(webView)
    }

    @objc private func reloadInterface() {
        if serviceWasReady {
            prepareToLeave { [weak self] allowed in
                if allowed { self?.showEmbeddedInterface(forceReload: true) }
            }
        }
    }

    @objc private func openDataFolder() {
        try? FileManager.default.createDirectory(at: dataRoot, withIntermediateDirectories: true)
        NSWorkspace.shared.open(dataRoot)
    }

    @objc private func openLogFolder() {
        try? FileManager.default.createDirectory(at: supportRoot, withIntermediateDirectories: true)
        NSWorkspace.shared.open(supportRoot)
    }

    @objc private func retryLaunch() {
        serviceWasReady = false
        statusLabel.textColor = NSColor.labelColor
        retryButton.isHidden = true
        if runtimeLooksReady() {
            startServer()
        } else {
            installRuntime()
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        appendLog("内置数据系统界面已载入。\n")
        if !webView.isHidden && window.isKeyWindow {
            window.makeFirstResponder(webView)
        }
    }

    func webView(
        _ webView: WKWebView,
        didFailProvisionalNavigation navigation: WKNavigation!,
        withError error: Error
    ) {
        showFailure("内置界面载入失败", detail: error.localizedDescription)
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
