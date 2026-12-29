import Foundation

let korean = Locale.preferredLanguages.first?.hasPrefix("ko") ?? false
func say(_ ko: String, _ en: String) -> String { korean ? ko : en }

/// What `naya home` tells its page (nayac/homepage.py), as far as the app needs it. What it means has been decided there, in Naya.
struct State: Decodable {
    struct Head: Decodable { let tone, name: String }
    struct Tile: Decodable { let name, kind, say, tone: String; let live: Bool }
    struct Card: Decodable, Equatable { let kind, name, say: String }
    let title: String
    let head: Head?
    let tiles: [Tile]
    let cards: [Card]
}

/// The cards that somebody has to hear of: something needs a person, or the agent has mended something. How often is no news, only that.
func news(_ before: State?, _ after: State) -> [State.Card] {
    guard let before else { return [] }
    return after.cards.filter { c in ["need", "did"].contains(c.kind) && !before.cards.contains { $0.kind == c.kind && $0.name == c.name && (c.kind == "need" || $0.say == c.say) } }
}

/// The settings of the app: a file, so that a person can read it. naya: "" is the one that the shell finds. env: goes before what the shell says.
struct Settings: Codable {
    var naya = "", projects: [String] = [], env: [String: String] = [:]

    static let folder = ProcessInfo.processInfo.environment["NAYA_APP_HOME"].map { URL(fileURLWithPath: $0) }
        ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("Naya")
    static let file = folder.appendingPathComponent("settings.json")

    static func read() -> Settings { (try? JSONDecoder().decode(Settings.self, from: Data(contentsOf: file))) ?? Settings() }

    func write() throws {
        try FileManager.default.createDirectory(at: Settings.folder, withIntermediateDirectories: true)
        let e = JSONEncoder()
        e.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        try e.encode(self).write(to: Settings.file, options: .atomic)
    }
}

/// What a terminal would have set. The Finder starts an app without it, and then neither naya nor Rust is found.
func shellSettings() -> [String: String] {
    let own = ProcessInfo.processInfo.environment, mark = "naya-\(UUID().uuidString)"
    let p = Process(), out = Pipe(), done = DispatchSemaphore(value: 0)
    p.executableURL = URL(fileURLWithPath: own["SHELL"] ?? "/bin/zsh")
    p.arguments = ["-l", "-i", "-c", "echo \(mark); /usr/bin/env -0; echo \(mark)"]
    p.standardOutput = out; p.standardError = FileHandle.nullDevice; p.standardInput = FileHandle.nullDevice
    var got = Data()
    guard (try? p.run()) != nil else { return own }
    DispatchQueue.global().async { got = out.fileHandleForReading.readDataToEndOfFile(); done.signal() }
    guard done.wait(timeout: .now() + 3) == .success else { kill(p.processIdentifier, SIGKILL); return own }  // it asks something, or hangs, and it may not hear a kinder word
    let parts = String(decoding: got, as: UTF8.self).components(separatedBy: mark)
    guard parts.count == 3 else { return own }
    var all = own
    for line in parts[1].drop(while: { $0 == "\n" }).split(separator: "\0") {
        if let i = line.firstIndex(of: "=") { all[String(line[..<i])] = String(line[line.index(after: i)...]) }
    }
    return all
}

func find(_ name: String, _ env: [String: String]) -> String? {
    ((env["PATH"] ?? "").split(separator: ":").map(String.init) + [NSHomeDirectory() + "/.local/bin", "/opt/homebrew/bin", "/usr/local/bin"])
        .map { $0 + "/" + name }.first { FileManager.default.isExecutableFile(atPath: $0) }
}
