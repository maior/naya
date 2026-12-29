import Foundation

/// A `naya ..` that this app has started. Its stdin is held open: when it closes, also because the app was killed, naya ends (--held).
final class Held {
    let p = Process(), hold = Pipe()
    private(set) var said: [String] = []

    /// All calls come on the main thread.
    init?(_ naya: String, _ args: [String], in folder: String, _ env: [String: String], heard: @escaping (String) -> Void, ended: @escaping (Int32) -> Void) {
        let out = Pipe()
        p.executableURL = URL(fileURLWithPath: naya); p.arguments = args; p.environment = env
        p.currentDirectoryURL = URL(fileURLWithPath: folder)
        p.standardInput = hold; p.standardOutput = out; p.standardError = out
        var rest = Data()
        let all = DispatchGroup()
        all.enter(); all.enter()  // it has ended, and all that it said was read
        out.fileHandleForReading.readabilityHandler = { h in
            let d = h.availableData
            rest.append(d)
            while let i = rest.firstIndex(of: 10) ?? (d.isEmpty && !rest.isEmpty ? rest.endIndex : nil) {
                let line = String(decoding: rest[rest.startIndex..<i], as: UTF8.self)
                rest = i < rest.endIndex ? Data(rest[rest.index(after: i)...]) : Data()
                DispatchQueue.main.async { self.said = self.said.suffix(50) + [line]; heard(line) }
            }
            if d.isEmpty { h.readabilityHandler = nil; all.leave() }
        }
        p.terminationHandler = { _ in all.leave() }
        guard (try? p.run()) != nil else {
            out.fileHandleForReading.readabilityHandler = nil
            all.leave(); all.leave()
            return nil
        }
        all.notify(queue: .main) { ended(self.p.terminationStatus) }
    }

    func end() { try? hold.fileHandleForWriting.close() }
}

/// A program of a project, as far as it was started from here.
final class Run {
    var held: Held?
    var live = false      // it was seen running
    var again = false     // start it once more as soon as it has ended
    var say = "", failed = false
}

/// A folder with a naya.toml: its `naya home`, what that says, and the programs that were started from here.
final class Project: NSObject, URLSessionDataDelegate {
    let folder: String
    private(set) var state: State?, page: URL?, note = ""
    private(set) var runs: [String: Run] = [:]
    var changed: (Project, [State.Card]) -> Void = { _, _ in }
    private var home: Held?, over = false, tries = 0, text = Data(), naya = "", env: [String: String] = [:]
    private lazy var web = URLSession(configuration: Project.direct, delegate: self, delegateQueue: .main)

    private static var direct: URLSessionConfiguration {
        let c = URLSessionConfiguration.ephemeral
        c.connectionProxyDictionary = [:]  // the proxy of a company does not know this computer
        return c
    }

    init(_ folder: String) { self.folder = folder }

    var name: String { state?.title.split(separator: " ").dropLast().joined(separator: " ") ?? URL(fileURLWithPath: folder).lastPathComponent }
    var tone: String { note.isEmpty ? state?.head?.tone ?? "quiet" : "quiet" }
    var servers: Int { runs.filter { r in r.value.held != nil && state?.tiles.first { $0.name == r.key }?.kind == "server" }.count }

    func open(_ naya: String, _ env: [String: String]) {
        self.naya = naya; self.env = env; begin()
    }

    private func begin() {
        guard !over else { return }
        guard FileManager.default.fileExists(atPath: folder + "/naya.toml") else {
            return told(say("\(folder) 가 없거나 naya.toml이 없습니다", "\(folder) is not there, or has no naya.toml"))
        }
        home = Held(naya, ["home", "--no-open", "--held"], in: folder, env, heard: { [weak self] line in
            guard let self, self.page == nil, let r = line.range(of: "http://127\\.0\\.0\\.1:[0-9]+", options: .regularExpression), let u = URL(string: String(line[r])) else { return }
            self.page = u; self.note = ""
            self.listen()
            self.changed(self, [])
        }, ended: { [weak self] code in
            guard let self, !self.over else { return }
            let said = self.home?.said.last ?? ""
            self.home = nil; self.page = nil
            if code == 2 { return self.told(say("Naya가 오래되었습니다. pip install -U naya-lang", "This Naya is too old. pip install -U naya-lang")) }
            self.tries += 1
            if self.tries > 5 { return self.told(said) }
            self.changed(self, [])
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.begin() }
        })
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in
            guard let self, self.home != nil, self.page == nil, self.note.isEmpty else { return }
            self.told(say("Naya를 켜는 중입니다\n맥이 폴더나 디스크를 읽어도 되는지 물으면 허용해 주세요", "Naya is starting\nWhen the Mac asks whether Naya may read a folder or a disk, allow it"))
        }
        if home == nil { told(say("Naya를 켤 수 없습니다: \(naya)", "Naya cannot be started: \(naya)")) }
    }

    func told(_ s: String) { note = s; changed(self, []) }

    func close() {
        over = true
        home?.end(); runs.values.forEach { $0.again = false; $0.held?.end() }
        web.invalidateAndCancel()
    }

    // MARK: what naya home says
    private func listen() {
        guard let page, !over else { return }
        text = Data()
        var q = URLRequest(url: page.appendingPathComponent("live"))
        q.timeoutInterval = 60  // it says something every 15 seconds
        web.dataTask(with: q).resume()
    }

    func urlSession(_ s: URLSession, dataTask: URLSessionDataTask, didReceive d: Data) {
        text.append(d)
        while let r = text.range(of: Data("\n\n".utf8)) {
            let one = text[text.startIndex..<r.lowerBound]
            text = Data(text[r.upperBound...])
            guard one.starts(with: Data("data: ".utf8)), let new = try? JSONDecoder().decode(State.self, from: one.dropFirst(6)) else { continue }
            tries = 0
            let fresh = news(state, new)
            state = new
            for t in new.tiles { if let r = runs[t.name], r.held != nil { r.live = r.live || t.live } }
            changed(self, fresh)
        }
    }

    func urlSession(_ s: URLSession, task: URLSessionTask, didCompleteWithError e: Error?) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { if self.home != nil { self.listen() } }
    }

    // MARK: the buttons
    /// What the button of a program says; nil for a library, which others run.
    func button(_ t: State.Tile) -> (title: String, may: Bool)? {
        let r = runs[t.name], held = r?.held != nil
        switch t.kind {
        case "library": return nil
        case "server":
            if !held { return t.live ? (say("다른 곳에서 켬", "Started elsewhere"), false) : (say("켜기", "Start"), true) }
            if t.live { return (say("끄기", "Stop"), true) }
            return r!.live ? (say("다시 켜기", "Start again"), true) : (say("취소", "Cancel"), true)
        default: return held ? (say("멈추기", "Stop"), true) : (say("돌리기", "Run"), true)
        }
    }

    func press(_ t: State.Tile) {
        guard let b = button(t), b.may else { return }
        let r = runs[t.name] ?? Run()
        runs[t.name] = r
        if let h = r.held {
            r.again = t.kind == "server" && !t.live && r.live  // it has stopped, and only its picture is there
            h.end()
        } else { start(t, r) }
        changed(self, [])
    }

    private func start(_ t: State.Tile, _ r: Run) {
        let server = t.kind == "server"
        r.live = false; r.again = false; r.failed = false
        r.say = server ? say("켜는 중", "starting") : say("도는 중", "running")
        var said: [String] = []
        r.held = Held(naya, ["run", t.name, "--held"], in: folder, env, heard: { [weak self] line in
            said = said.suffix(50) + [line]
            guard let self, !line.hasPrefix("ok: wrote "), !line.trimmingCharacters(in: .whitespaces).isEmpty else { return }
            r.say = line
            self.changed(self, [])
        }, ended: { [weak self] code in
            guard let self else { return }
            r.held = nil
            r.failed = code != 0 && !r.again
            if server && code == 0 { r.say = "" }
            if r.failed, let said = said.first(where: { $0.contains("error: ") }) { r.say = said }  // the lines after it point at the place
            if r.failed, let said = said.last(where: { $0.hasPrefix("[!_!] ") }) { r.say = String(said.dropFirst(6)) }  // the page says why
            if r.again && !self.over { self.start(t, r) }
            self.changed(self, [])
        })
        if r.held == nil { r.say = say("켤 수 없습니다", "it cannot be started"); r.failed = true }
    }
}
