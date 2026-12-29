#if TESTING
import Cocoa
import WebKit

/// Only in the app of the tests (make.py --test): presses the real buttons, and says what is really on the window.
enum Driver {
    static var told: [String] = []

    static func begin(_ a: App) {
        a.window.orderBack(nil)
        a.tell = { p, c in told.append("\(p.name) \(c.name): \(c.say)") }
        DispatchQueue.global().async {
            while let line = readLine() {
                guard let q = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any] else { continue }
                DispatchQueue.main.async { answer(a, q) }
            }
        }
    }

    static func reply(_ x: [String: Any]) {
        let d = try! JSONSerialization.data(withJSONObject: x)
        FileHandle.standardOutput.write(d + Data("\n".utf8))
    }

    static func all(_ v: NSView) -> [NSView] { [v] + v.subviews.flatMap(all) }
    static func named(_ v: NSView, _ id: String) -> [NSView] { all(v).filter { $0.identifier?.rawValue == id && !$0.isHiddenOrHasHiddenAncestor } }

    static func answer(_ a: App, _ q: [String: Any]) {
        let root = a.window.contentView!
        switch q["do"] as! String {
        case "press":
            let b = named(root, q["id"] as! String).compactMap { $0 as? NSButton }.first
            let may = b?.isEnabled ?? false
            b?.performClick(nil)
            reply(["ok": may])
        case "choose":
            a.table.selectRowIndexes([q["row"] as! Int], byExtendingSelection: false)
            reply(["ok": true])
        case "add": reply(["ok": a.add(q["folder"] as! String)])
        case "close":
            a.window.performClose(nil)
            reply(["ok": true])
        case "script": a.web.evaluateJavaScript(q["text"] as! String) { got, _ in reply(["got": got.map { "\($0)" } ?? ""]) }
        case "shot":
            a.window.setContentSize(NSSize(width: q["width"] as? Double ?? 1080, height: q["height"] as? Double ?? 720))
            a.window.appearance = NSAppearance(named: q["dark"] as? Bool == true ? .darkAqua : .aqua)
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) { shot(a, q["to"] as! String) }
        case "quit": NSApp.terminate(nil)
        default: a.web.evaluateJavaScript("document.body.innerText") { text, _ in look(a, root, a.web.isHidden ? "" : text as? String ?? "") }
        }
    }

    static func look(_ a: App, _ root: NSView, _ text: String) {
        let programs: [[String: Any]] = named(root, "program").map { v in
            let labels = all(v).compactMap { $0 as? NSTextField }, b = all(v).compactMap { $0 as? NSButton }.first, under = labels.first { $0.identifier?.rawValue == "say" }
            return ["name": labels[0].stringValue, "button": b?.title as Any? ?? NSNull(), "say": under?.stringValue ?? "", "failed": under?.textColor == .systemRed]
        }
        var projects: [[String: Any]] = []
        a.table.enumerateAvailableRowViews { v, row in
            guard row >= 0, let cell = v.view(atColumn: 0) as? NSTableCellView, let colour = (cell.subviews.first as? NSImageView)?.contentTintColor else { return }
            let parts = cell.subviews.map { $0.convert($0.bounds, to: root) }
            projects.append(["row": row, "gap": parts[1].minX - parts[0].maxX, "cut": cell.textField!.intrinsicContentSize.width > parts[1].width + 1, "name": cell.textField!.stringValue, "tone": tones.first { $0.colour == colour }?.tone ?? ""])
        }
        projects.sort { ($0["row"] as! Int) < ($1["row"] as! Int) }
        reply(["programs": programs, "projects": projects, "bar": a.item.button!.title, "note": a.note.isHiddenOrHasHiddenAncestor ? "" : a.note.stringValue,
               "page": a.web.url?.absoluteString ?? "", "text": text, "window": a.window.isVisible, "windows": ([a.window] + a.pictures).filter(\.isVisible).count,
               "told": told, "side": a.table.enclosingScrollView!.frame.width, "main": a.web.frame.width, "leaving": a.question(a.servers)])
    }

    /// The window as the system draws it. The own window needs no permission; the function is only hidden from Swift.
    static func shot(_ a: App, _ to: String) {
        typealias Make = @convention(c) (CGRect, UInt32, UInt32, UInt32) -> Unmanaged<CGImage>?
        let make = unsafeBitCast(dlsym(UnsafeMutableRawPointer(bitPattern: -2), "CGWindowListCreateImage"), to: Make?.self)
        let image = make?(.null, 8, UInt32(a.window.windowNumber), 1)?.takeRetainedValue()  // this window alone, without its shadow
        let png = image.flatMap { NSBitmapImageRep(cgImage: $0).representation(using: .png, properties: [:]) }
        try? png?.write(to: URL(fileURLWithPath: to))
        reply(["ok": png != nil])
    }
}
#endif
