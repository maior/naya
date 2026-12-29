import Cocoa
import UserNotifications
import WebKit

/// What a tone of `naya home` looks like in the list and in the menu bar. The worst comes first.
let tones: [(tone: String, colour: NSColor, sign: String, words: String)] = [
    ("bad", .systemRed, "exclamationmark.triangle.fill", say("봐 주세요", "Needs you")),
    ("work", .systemYellow, "wrench.and.screwdriver.fill", say("고치는 중", "At work")),
    ("wait", .systemOrange, "questionmark.circle", say("알 수 없음", "Unclear")),
    ("good", .systemGreen, "checkmark.circle", say("괜찮음", "All well")),
    ("quiet", .tertiaryLabelColor, "circle.dashed", "Naya"),
]

final class App: NSObject, NSApplicationDelegate, NSTableViewDataSource, NSTableViewDelegate, WKNavigationDelegate, WKUIDelegate, UNUserNotificationCenterDelegate {
    var settings = Settings.read(), projects: [Project] = [], env: [String: String]?, naya = "", oops = ""
    var window: NSWindow!, table = NSTableView(), web: WKWebView!, strip = NSStackView(), foot = NSView(), note = NSTextField(wrappingLabelWithString: ""), opener: NSButton!, item: NSStatusItem!
    var pictures: [NSWindow] = [], drawn = "", asked = false
    var tell: (Project, State.Card) -> Void = { _, _ in }
    var chosen: Project? { projects.indices.contains(table.selectedRow) ? projects[table.selectedRow] : nil }

    func applicationDidFinishLaunching(_ n: Notification) {
        window = Self.window("Naya", 1080, 720)
        window.contentView = content()
        window.setFrameAutosaveName("Naya")
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        NSApp.mainMenu = menus()
        projects = settings.projects.map(made)
        table.reloadData()
        if !projects.isEmpty { table.selectRowIndexes([0], byExtendingSelection: false) }
        tell = notify
        #if TESTING
        Driver.begin(self)
        #else
        UNUserNotificationCenter.current().delegate = self
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)
        #endif
        draw()
        DispatchQueue.global().async {
            let shell = shellSettings()
            DispatchQueue.main.async { self.ready(shell) }
        }
    }

    func ready(_ shell: [String: String]) {
        var e = shell.merging(settings.env) { $1 }
        e["LC_ALL"] = nil; e["LC_MESSAGES"] = nil
        e["LANG"] = say("ko_KR.UTF-8", "en_US.UTF-8"); e["PYTHONUTF8"] = "1"
        env = e
        naya = settings.naya.isEmpty ? find("naya", e) ?? "" : settings.naya
        if !naya.isEmpty { projects.forEach { $0.open(naya, e) } }
        draw()
    }

    // MARK: the projects
    func made(_ folder: String) -> Project {
        let p = Project(folder)
        p.changed = { [weak self] p, fresh in
            fresh.forEach { self?.tell(p, $0) }
            self?.draw()
        }
        return p
    }

    @discardableResult func add(_ folder: String) -> Bool {
        oops = ""
        defer { draw() }
        guard FileManager.default.fileExists(atPath: folder + "/naya.toml") else {
            oops = say("그 폴더에는 naya.toml이 없습니다. Naya 프로젝트의 폴더를 여세요", "That folder has no naya.toml. Open the folder of a Naya project")
            return false
        }
        var row = projects.firstIndex { $0.folder == folder }
        if row == nil {
            projects.append(made(folder))
            row = projects.count - 1
            table.reloadData()
            save()
            if let env, !naya.isEmpty { projects[row!].open(naya, env) }
        }
        table.selectRowIndexes([row!], byExtendingSelection: false)
        return true
    }

    func save() {
        settings.projects = projects.map(\.folder)
        do { try settings.write() } catch { oops = error.localizedDescription }
    }

    @objc func choose(_: Any?) {
        let o = NSOpenPanel()
        o.canChooseDirectories = true; o.canChooseFiles = false
        o.message = say("naya.toml이 있는 폴더를 고르세요", "Choose a folder with a naya.toml")
        if o.runModal() == .OK, let u = o.url { add(u.path) }
    }

    @objc func remove(_: Any?) {
        guard let p = chosen else { return }
        if p.servers > 0 && !sure(p.servers) { return }
        let row = table.selectedRow
        p.close()
        projects.remove(at: row)
        table.reloadData()
        if !projects.isEmpty { table.selectRowIndexes([min(row, projects.count - 1)], byExtendingSelection: false) }
        save(); draw()
    }

    @objc func press(_ b: NSButton) {
        guard let p = chosen, let t = p.state?.tiles.first(where: { $0.name == b.identifier?.rawValue }) else { return }
        #if !TESTING
        if !asked { asked = true; UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in } }
        #endif
        p.press(t)
    }

    // MARK: how it looks
    static func window(_ title: String, _ w: CGFloat, _ h: CGFloat) -> NSWindow {
        let x = NSWindow(contentRect: NSRect(x: 0, y: 0, width: w, height: h), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        x.title = title; x.isReleasedWhenClosed = false; x.contentMinSize = NSSize(width: 640, height: 420); x.center()
        return x
    }

    func content() -> NSView {
        let c = WKWebViewConfiguration()
        c.websiteDataStore = .nonPersistent()
        web = view(c)
        let column = NSTableColumn()
        table.addTableColumn(column); table.headerView = nil; table.style = .sourceList; table.rowHeight = 34; table.backgroundColor = .clear
        table.dataSource = self; table.delegate = self
        table.setAccessibilityLabel(say("내 프로젝트", "My projects"))
        let list = NSScrollView()
        list.documentView = table; list.drawsBackground = false; list.hasVerticalScroller = true
        opener = NSButton(title: say("폴더 열기", "Open a folder"), image: NSImage(systemSymbolName: "plus", accessibilityDescription: nil)!, target: self, action: #selector(choose))
        opener.isBordered = false
        let less = NSButton(image: NSImage(systemSymbolName: "minus", accessibilityDescription: say("목록에서 빼기", "Take it out of the list"))!, target: self, action: #selector(remove))
        less.symbolConfiguration = .init(pointSize: 13, weight: .regular); less.isBordered = false; less.identifier = .init("remove"); less.toolTip = say("목록에서 빼기. 폴더는 그대로 있습니다", "Take it out of the list. The folder stays")
        let side = NSVisualEffectView()
        side.material = .sidebar
        place(list, in: side, [list.topAnchor.constraint(equalTo: side.topAnchor, constant: 8), list.leadingAnchor.constraint(equalTo: side.leadingAnchor), list.trailingAnchor.constraint(equalTo: side.trailingAnchor)])
        place(opener, in: side, [opener.leadingAnchor.constraint(equalTo: side.leadingAnchor, constant: 14), opener.bottomAnchor.constraint(equalTo: side.bottomAnchor, constant: -12), opener.topAnchor.constraint(equalTo: list.bottomAnchor, constant: 8)])
        place(less, in: side, [less.trailingAnchor.constraint(equalTo: side.trailingAnchor, constant: -14), less.centerYAnchor.constraint(equalTo: opener.centerYAnchor)])

        strip.orientation = .horizontal; strip.spacing = 10; strip.edgeInsets = NSEdgeInsets(top: 10, left: 16, bottom: 10, right: 16)
        let roll = NSScrollView()
        roll.documentView = strip; roll.hasHorizontalScroller = true; roll.autohidesScrollers = true; roll.drawsBackground = false
        strip.translatesAutoresizingMaskIntoConstraints = false
        let line = NSBox()
        line.boxType = .separator
        place(line, in: foot, [line.topAnchor.constraint(equalTo: foot.topAnchor), line.leadingAnchor.constraint(equalTo: foot.leadingAnchor), line.trailingAnchor.constraint(equalTo: foot.trailingAnchor)])
        place(roll, in: foot, [roll.topAnchor.constraint(equalTo: line.bottomAnchor), roll.leadingAnchor.constraint(equalTo: foot.leadingAnchor), roll.trailingAnchor.constraint(equalTo: foot.trailingAnchor), roll.bottomAnchor.constraint(equalTo: foot.bottomAnchor),
                               strip.topAnchor.constraint(equalTo: roll.contentView.topAnchor), strip.leadingAnchor.constraint(equalTo: roll.contentView.leadingAnchor), strip.heightAnchor.constraint(equalTo: roll.contentView.heightAnchor), foot.heightAnchor.constraint(equalToConstant: 84)])
        note.alignment = .center; note.font = .systemFont(ofSize: 17); note.isSelectable = true
        let main = NSView()
        place(web, in: main, [web.topAnchor.constraint(equalTo: main.topAnchor), web.leadingAnchor.constraint(equalTo: main.leadingAnchor), web.trailingAnchor.constraint(equalTo: main.trailingAnchor)])
        place(foot, in: main, [foot.topAnchor.constraint(equalTo: web.bottomAnchor), foot.leadingAnchor.constraint(equalTo: main.leadingAnchor), foot.trailingAnchor.constraint(equalTo: main.trailingAnchor), foot.bottomAnchor.constraint(equalTo: main.bottomAnchor)])
        place(note, in: main, [note.centerXAnchor.constraint(equalTo: main.centerXAnchor), note.centerYAnchor.constraint(equalTo: main.centerYAnchor), note.widthAnchor.constraint(lessThanOrEqualTo: main.widthAnchor, constant: -80)])
        let split = NSSplitView()
        split.isVertical = true; split.dividerStyle = .thin
        split.addArrangedSubview(side); split.addArrangedSubview(main)
        split.setHoldingPriority(.init(260), forSubviewAt: 0)
        side.widthAnchor.constraint(greaterThanOrEqualToConstant: 170).isActive = true
        side.widthAnchor.constraint(lessThanOrEqualToConstant: 320).isActive = true
        let start = side.widthAnchor.constraint(equalToConstant: 210)
        start.priority = .init(480); start.isActive = true
        return split
    }

    func place(_ v: NSView, in parent: NSView, _ c: [NSLayoutConstraint]) {
        v.translatesAutoresizingMaskIntoConstraints = false
        parent.addSubview(v)
        NSLayoutConstraint.activate(c)
    }

    func numberOfRows(in _: NSTableView) -> Int { projects.count }

    func tableView(_: NSTableView, viewFor _: NSTableColumn?, row: Int) -> NSView? {
        let p = projects[row], cell = NSTableCellView(), t = tones.first { $0.tone == p.tone } ?? tones.last!
        let dot = NSImageView(image: NSImage(systemSymbolName: "circle.fill", accessibilityDescription: t.words)!), name = NSTextField(labelWithString: p.name)
        dot.contentTintColor = t.colour; dot.symbolConfiguration = .init(pointSize: 9, weight: .regular)
        name.font = .systemFont(ofSize: 14); name.lineBreakMode = .byTruncatingTail; cell.textField = name; cell.toolTip = p.folder
        name.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        place(dot, in: cell, [dot.leadingAnchor.constraint(equalTo: cell.leadingAnchor, constant: 4), dot.widthAnchor.constraint(equalToConstant: 12), dot.centerYAnchor.constraint(equalTo: cell.centerYAnchor)])
        place(name, in: cell, [name.leadingAnchor.constraint(equalTo: dot.trailingAnchor, constant: 8), name.centerYAnchor.constraint(equalTo: cell.centerYAnchor), name.trailingAnchor.constraint(equalTo: cell.trailingAnchor, constant: -4)])
        return cell
    }

    func tableViewSelectionDidChange(_: Notification) { oops = ""; draw() }

    /// What the window has to say instead of a page.
    var words: String {
        if !oops.isEmpty { return oops }
        if env != nil && naya.isEmpty { return say("Naya가 없습니다. 터미널에서 이렇게 설치하세요\npip install naya-lang", "There is no Naya. Install it in a terminal\npip install naya-lang") }
        guard let p = chosen else { return say("폴더 열기로 Naya 프로젝트를 여세요", "Open a folder with a Naya project") }
        return p.note
    }

    func draw() {
        let p = chosen, words = words
        table.enumerateAvailableRowViews { v, row in
            guard self.projects.indices.contains(row), let cell = v.view(atColumn: 0) as? NSTableCellView else { return }
            let t = tones.first { $0.tone == self.projects[row].tone } ?? tones.last!
            if cell.textField?.stringValue != self.projects[row].name { cell.textField?.stringValue = self.projects[row].name }
            (cell.subviews.first as? NSImageView)?.contentTintColor = t.colour
        }
        window.title = p?.name ?? "Naya"
        note.stringValue = words
        note.isHidden = words.isEmpty
        web.isHidden = !words.isEmpty || p?.page == nil
        if let page = p?.page, web.url?.port != page.port { web.load(URLRequest(url: page)) }
        programs(words.isEmpty ? p : nil)
        bar()
    }

    func programs(_ p: Project?) {
        let tiles = p?.state?.tiles.filter { p!.button($0) != nil } ?? []
        foot.isHidden = tiles.isEmpty
        let new = tiles.map { t in "\(p!.folder)|\(t.name)|\(p!.button(t)?.title ?? "")|\(p!.runs[t.name]?.say ?? "")|\(p!.runs[t.name]?.failed ?? false)" }.joined(separator: "\n")
        if new == drawn { return }  // a button must not be exchanged under the mouse
        drawn = new
        strip.arrangedSubviews.forEach { $0.removeFromSuperview() }
        for t in tiles {
            let b = p!.button(t)!, r = p!.runs[t.name]
            let name = NSTextField(labelWithString: t.name), under = NSTextField(labelWithString: t.kind == "server" && t.live ? say("답하는 중", "answering") : r?.say ?? "")
            name.font = .boldSystemFont(ofSize: 13)
            under.font = .systemFont(ofSize: 12); under.textColor = r?.failed == true ? .systemRed : .secondaryLabelColor
            under.lineBreakMode = .byTruncatingTail; under.toolTip = r?.held == nil && r?.failed != true ? nil : under.stringValue; under.identifier = .init("say")
            under.widthAnchor.constraint(lessThanOrEqualToConstant: 260).isActive = true
            let text = NSStackView(views: under.stringValue.isEmpty ? [name] : [name, under])
            text.orientation = .vertical; text.alignment = .leading; text.spacing = 2
            let one = NSStackView(views: [text])
            one.spacing = 14
            let x = NSButton(title: b.title, target: self, action: #selector(press))
            x.identifier = .init(t.name); x.isEnabled = b.may; x.bezelStyle = .rounded; x.controlSize = .large
            if t.kind == "server" && !t.live && b.may && r?.held == nil { x.bezelColor = .controlAccentColor }
            x.setAccessibilityLabel("\(t.name): \(b.title)")
            one.addArrangedSubview(x)
            let box = NSBox()  // its border follows the light and the dark
            box.boxType = .custom; box.cornerRadius = 10; box.borderColor = .separatorColor; box.titlePosition = .noTitle; box.identifier = .init("program")
            box.contentViewMargins = .zero
            place(one, in: box.contentView!, [one.topAnchor.constraint(equalTo: box.contentView!.topAnchor, constant: 7), one.bottomAnchor.constraint(equalTo: box.contentView!.bottomAnchor, constant: -7),
                                              one.leadingAnchor.constraint(equalTo: box.contentView!.leadingAnchor, constant: 14), one.trailingAnchor.constraint(equalTo: box.contentView!.trailingAnchor, constant: -12)])
            strip.addArrangedSubview(box)
        }
    }

    // MARK: the menu bar
    func bar() {
        let t = tones.first { t in projects.contains { $0.tone == t.tone } } ?? tones.last!
        item.button?.image = NSImage(systemSymbolName: t.sign, accessibilityDescription: nil)
        item.button?.title = t.words; item.button?.imagePosition = .imageLeading
        let m = NSMenu()
        for (n, p) in projects.enumerated() {
            let s = tones.first { $0.tone == p.tone } ?? tones.last!
            let i = NSMenuItem(title: p.name, action: #selector(show), keyEquivalent: "")
            i.target = self; i.tag = n; i.image = NSImage(systemSymbolName: s.sign, accessibilityDescription: s.words)
            m.addItem(i)
        }
        if !projects.isEmpty { m.addItem(.separator()) }
        m.addItem(withTitle: say("창 열기", "Open the window"), action: #selector(front), keyEquivalent: "").target = self
        m.addItem(withTitle: say("Naya 끝내기", "Quit Naya"), action: #selector(NSApplication.terminate), keyEquivalent: "")
        if item.menu?.items.map(\.title) != m.items.map(\.title) || item.menu?.items.map({ $0.image?.accessibilityDescription }) != m.items.map({ $0.image?.accessibilityDescription }) { item.menu = m }
    }

    @objc func show(_ i: NSMenuItem) { table.selectRowIndexes([i.tag], byExtendingSelection: false); front(nil) }
    @objc func front(_: Any?) { NSApp.activate(ignoringOtherApps: true); window.makeKeyAndOrderFront(nil) }

    func menus() -> NSMenu {
        func menu(_ title: String, _ items: [NSMenuItem]) -> NSMenuItem {
            let i = NSMenuItem(), m = NSMenu(title: title)
            items.forEach(m.addItem); i.submenu = m
            return i
        }
        let open = NSMenuItem(title: say("폴더 열기…", "Open a folder…"), action: #selector(choose), keyEquivalent: "o")
        open.target = self
        let all = NSMenu()
        all.addItem(menu("Naya", [NSMenuItem(title: say("Naya 끝내기", "Quit Naya"), action: #selector(NSApplication.terminate), keyEquivalent: "q")]))
        all.addItem(menu(say("프로젝트", "Project"), [open, NSMenuItem(title: say("창 닫기", "Close the window"), action: #selector(NSWindow.performClose), keyEquivalent: "w")]))
        all.addItem(menu(say("편집", "Edit"), [NSMenuItem(title: say("복사", "Copy"), action: #selector(NSText.copy(_:)), keyEquivalent: "c")]))
        return all
    }

    // MARK: the notifications
    func notify(_ p: Project, _ c: State.Card) {
        let n = UNMutableNotificationContent()
        n.title = "\(p.name) · \(c.name)"; n.body = c.say; n.userInfo = ["folder": p.folder]
        if c.kind == "need" { n.sound = .default }
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: UUID().uuidString, content: n, trigger: nil))
    }

    func userNotificationCenter(_: UNUserNotificationCenter, willPresent _: UNNotification, withCompletionHandler done: @escaping (UNNotificationPresentationOptions) -> Void) { done([.banner, .sound]) }

    func userNotificationCenter(_: UNUserNotificationCenter, didReceive r: UNNotificationResponse, withCompletionHandler done: @escaping () -> Void) {
        let folder = r.notification.request.content.userInfo["folder"] as? String
        DispatchQueue.main.async {
            if let row = self.projects.firstIndex(where: { $0.folder == folder }) { self.table.selectRowIndexes([row], byExtendingSelection: false) }
            self.front(nil)
            done()
        }
    }

    // MARK: the pages. They get nothing from the app, for what an AI has written may be on them; a server is started by the buttons only
    func view(_ c: WKWebViewConfiguration) -> WKWebView {
        let w = WKWebView(frame: .zero, configuration: c)
        w.navigationDelegate = self; w.uiDelegate = self; w.allowsLinkPreview = false
        return w
    }

    func here(_ u: URL?) -> Bool { u?.scheme == "http" && u?.host == "127.0.0.1" }

    func webView(_: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) { decisionHandler(here(a.request.url) ? .allow : .cancel) }

    func webView(_: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures _: WKWindowFeatures) -> WKWebView? {
        guard here(a.request.url) else { return nil }
        let w = Self.window("Naya", 1100, 760), v = view(c)
        w.contentView = v
        pictures = pictures.filter(\.isVisible) + [w]
        #if TESTING
        w.orderBack(nil)
        #else
        w.makeKeyAndOrderFront(nil)
        #endif
        return v
    }

    func webView(_ v: WKWebView, didFinish _: WKNavigation!) { if v != web, let t = v.title, !t.isEmpty { v.window?.title = t } }

    func webViewWebContentProcessDidTerminate(_ v: WKWebView) { v.reload() }

    // MARK: the end
    func applicationShouldTerminateAfterLastWindowClosed(_: NSApplication) -> Bool { false }  // the menu bar goes on

    func applicationShouldHandleReopen(_: NSApplication, hasVisibleWindows _: Bool) -> Bool { front(nil); return true }

    func question(_ n: Int) -> String {
        n == 0 ? "" : say("여기서 켠 서버 \(n)개가 함께 꺼집니다", n == 1 ? "1 server that was started here ends too" : "\(n) servers that were started here end too")
    }

    func sure(_ n: Int) -> Bool {
        #if TESTING
        return true
        #else
        let a = NSAlert()
        a.messageText = question(n)
        a.addButton(withTitle: say("끄기", "End")); a.addButton(withTitle: say("취소", "Cancel"))
        return a.runModal() == .alertFirstButtonReturn
        #endif
    }

    var servers: Int { projects.reduce(0) { $0 + $1.servers } }

    func applicationShouldTerminate(_: NSApplication) -> NSApplication.TerminateReply { servers == 0 || sure(servers) ? .terminateNow : .terminateCancel }

    func applicationWillTerminate(_: Notification) { projects.forEach { $0.close() } }
}
