// Check-in widget: a desktop card for morning and evening check-ins. One file, AppKit + WebKit.
// widget.html draws everything; this file owns the window, the log, the calendar and talking to Clawd.
// Log: ~/.checkin/log.jsonl (one JSON object per check-in). Insight: ~/.checkin/insight.txt (written by a weekly routine).
// Weekly: ~/.checkin/weekly.jsonl, one row per Friday reflection: {"week": Monday YYYY-MM-DD, "worked", "didnt", "change"} (free text).
import Cocoa
import WebKit

let home = NSHomeDirectory()
// CHECKIN_DIR points the widget at a copy of the data for testing; unset means ~/.checkin.
let dataDir = ProcessInfo.processInfo.environment["CHECKIN_DIR"] ?? home + "/.checkin", logPath = dataDir + "/log.jsonl", insightPath = dataDir + "/insight.txt"
let winsPath = dataDir + "/wins.jsonl", dropPath = dataDir + "/drop.json", diaryPath = dataDir + "/diary.json", postcardsPath = dataDir + "/postcards.json"
let projectsPath = dataDir + "/projects.json" // expeditions: written by the nightly scan, /track and the widget
let minePath = dataDir + "/mine.json" // Anne's own words per project (line, note, place on the hill): only her taps write it, so no agent can overwrite them
let petDir = home + "/.claude-pet"
// Phone: Scriptable's iCloud folder. The phone widget (Clawd.js) reads clawd/phone.json + photo.jpg; phone check-ins land in clawd/inbox/.
let phoneRoot = ProcessInfo.processInfo.environment["CHECKIN_PHONE_DIR"] ?? home + "/Library/Mobile Documents/iCloud~dk~simonbs~Scriptable/Documents"
let phoneDir = phoneRoot + "/clawd"
let res = Bundle.main.resourceURL!
let W: CGFloat = 340, H: CGFloat = 500 // the card; the projects drawer below it adds 48 closed or 338 open
func windowHeight(_ drawerOpen: Bool) -> CGFloat { H + 8 + (drawerOpen ? 330 : 40) }

final class Panel: NSPanel { override var canBecomeKey: Bool { true } } // lets the text fields take typing

// The card's top strip (status line + clock) has nothing clickable, so it doubles as the drag handle.
final class Web: WKWebView {
    override func acceptsFirstMouse(for e: NSEvent?) -> Bool { true }
    override func mouseDown(with e: NSEvent) {
        let p = e.locationInWindow // only the card's top strip drags: the day setup panel beside it stays clickable
        if p.y > bounds.height - 120 && p.x < W { window?.performDrag(with: e) } else { super.mouseDown(with: e) }
    }
}

func today() -> String { let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd"; return f.string(from: Date()) }

final class App: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate {
    var win: Panel!, web: Web!, resizing = false, drawerOpen = UserDefaults.standard.bool(forKey: "drawer")
    var sideOpen = false, xBeforeSide: CGFloat? // day setup opens as a panel to the right of the card
    var brief: Panel? // the morning briefing, attached to the card's right like day setup; it moves with the widget
    var width: CGFloat { sideOpen ? W + 12 + 330 : W }
    // Opts out of App Nap so the 30 s timer (clock, Clawd's meeting heads-ups) stays on time. Sleep still allowed.
    let busy = ProcessInfo.processInfo.beginActivity(options: .userInitiatedAllowingIdleSystemSleep, reason: "check-in timers")
    var calendar = false, todaysEvents: [[String: Any]] = [], todaysFocus: [[String: Any]] = [], nextWeek: [Double] = [], calDay = "", fetching = false, lastTry = Date.distantPast

    func applicationDidFinishLaunching(_ n: Notification) {
        try? FileManager.default.createDirectory(atPath: dataDir + "/routines", withIntermediateDirectories: true) // routine manifests, one file per routine
        let vf = NSScreen.main!.visibleFrame
        // Last dragged position (saved as the card's top edge, since the drawer changes the height), or top-right on first launch.
        let ud = UserDefaults.standard, h = windowHeight(drawerOpen)
        let x = ud.object(forKey: "x") as? CGFloat ?? vf.maxX - W - 24
        let top = ud.object(forKey: "top") as? CGFloat ?? (ud.object(forKey: "y") as? CGFloat).map { $0 + H } ?? vf.maxY - 24
        win = Panel(contentRect: NSRect(x: x, y: max(vf.minY, top - h), width: W, height: h),
                    styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        win.isOpaque = false; win.backgroundColor = .clear; win.hasShadow = false
        win.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.desktopIconWindow)) + 1) // sits on the desktop, under app windows
        win.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle]
        let cfg = WKWebViewConfiguration()
        cfg.userContentController.add(self, name: "checkin")
        web = Web(frame: NSRect(x: 0, y: 0, width: W, height: h), configuration: cfg)
        web.setValue(false, forKey: "drawsBackground")
        web.autoresizingMask = [.width, .height]
        web.navigationDelegate = self
        win.contentView = web
        web.loadFileURL(res.appendingPathComponent("widget.html"), allowingReadAccessTo: res)
        win.orderFrontRegardless()
        // Opens the briefing once a weekday between 06:00 and 11:00: at launch, and on wake or unlock, so Monday's paper
        // comes up after a weekend the widget slept through (Anne, 30 Oct: "I'll still need a reminder, especially after the weekend").
        let morning = { [weak self] in
            let wd = Calendar.current.component(.weekday, from: Date()), hr = Calendar.current.component(.hour, from: Date())
            if (2...6).contains(wd), (6..<11).contains(hr), UserDefaults.standard.string(forKey: "briefShown") != today() {
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { self?.openBriefing() }
            }
        }
        morning()
        NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) { _ in morning() }
        DistributedNotificationCenter.default().addObserver(forName: NSNotification.Name("com.apple.screenIsUnlocked"), object: nil, queue: .main) { _ in morning() }
        // ponytail: if a monitor goes away the saved spot can be off-screen; delete the x/y defaults to reset
        // Laptop opens in the morning: fetch the calendar fresh, so changes made since last night show up.
        NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) { _ in
            DispatchQueue.main.asyncAfter(deadline: .now() + 20) { self.refreshCalendar() } // give Wi-Fi a moment
        }
        NotificationCenter.default.addObserver(forName: NSWindow.didMoveNotification, object: win, queue: .main) { _ in
            if self.resizing { return } // opening the drawer isn't a move you made
            ud.set(self.win.frame.minX, forKey: "x"); ud.set(self.win.frame.maxY, forKey: "top") // Clawd perches on "top" too
        }

        Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { _ in self.push() }
        Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { _ in self.runTest() }
    }

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) { push() }

    // Verified daily quotes (quotes.json in Resources), read once.
    lazy var quotes: String = {
        guard let d = try? Data(contentsOf: res.appendingPathComponent("quotes.json")), (try? JSONSerialization.jsonObject(with: d)) is [Any] else { return "[]" }
        return String(data: d, encoding: .utf8) ?? "[]"
    }()

    func writeJSON(_ obj: Any, _ path: String) {
        if let d = try? JSONSerialization.data(withJSONObject: obj, options: [.prettyPrinted, .sortedKeys]) {
            try? d.write(to: URL(fileURLWithPath: path), options: .atomic)
        }
    }
    // What you actually use, for the Friday review's setup check: one line per moment in ~/.checkin/usage.jsonl.
    func usage(_ ev: String) {
        let f = ISO8601DateFormatter(); f.formatOptions = [.withInternetDateTime]
        if let d = try? JSONSerialization.data(withJSONObject: ["t": f.string(from: Date()), "ev": String(ev.prefix(60))], options: [.sortedKeys]) {
            append(String(data: d, encoding: .utf8)!, to: dataDir + "/usage.jsonl")
        }
    }
    func append(_ line: String, to path: String) {
        if let h = FileHandle(forWritingAtPath: path) { h.seekToEndOfFile(); h.write((line + "\n").data(using: .utf8)!); h.closeFile() }
        else { try? (line + "\n").write(toFile: path, atomically: true, encoding: .utf8) }
    }

    // Today's timed events (minutes from midnight) from the Google iCal address, via cal.py in ~/.checkin/venv.
    func refreshCalendar() {
        if fetching { return }
        fetching = true; lastTry = Date()
        let p = Process(), pipe = Pipe()
        p.executableURL = URL(fileURLWithPath: home + "/.checkin/venv/bin/python") // the real venv, also when CHECKIN_DIR points at a copy
        p.arguments = [res.appendingPathComponent("cal.py").path]
        p.standardOutput = pipe
        p.terminationHandler = { p in
            let raw = pipe.fileHandleForReading.readDataToEndOfFile(), out = (try? JSONSerialization.jsonObject(with: raw)) as? [String: Any]
            if p.terminationStatus == 0, out?["events"] != nil { try? raw.write(to: URL(fileURLWithPath: dataDir + "/cal-cache.json")) } // the briefing opens on this copy instead of waiting 7 s for its own fetch
            DispatchQueue.main.async {
                self.fetching = false
                if p.terminationStatus == 0, let ev = out?["events"] as? [[String: Any]] {
                    self.calendar = true; self.todaysEvents = ev; self.todaysFocus = out?["focus"] as? [[String: Any]] ?? []; self.nextWeek = out?["next_week"] as? [Double] ?? []; self.calDay = today()
                } else if self.calDay != today() { self.lastTry = Date(timeIntervalSinceNow: -1680); self.calendar = false; self.todaysEvents = []; self.todaysFocus = []; self.nextWeek = [] } // keep today's last good copy only
                self.push()
            }
        }
        do { try p.run() } catch { fetching = false }
    }
    func events() -> [[String: Any]] { todaysEvents }
    // Today's meetings for Clawd: it stays quiet during them and stretches after a long run.
    func shareMeetings() {
        let busy = events().compactMap { e -> [Int]? in guard let s = e["s"] as? Int, let x = e["e"] as? Int else { return nil }; return [s, x] }
        if let d = try? JSONSerialization.data(withJSONObject: ["date": today(), "busy": busy]) { try? d.write(to: URL(fileURLWithPath: petDir + "/meetings.json"), options: .atomic) }
    }

    func push() {
        // Calendar is fetched once a day (~5 MB); heads-ups run to the minute off that copy. A failed fetch retries every 30 min.
        if calDay != today() && Date().timeIntervalSince(lastTry) > 1800 { refreshCalendar() }
        phoneImport(); shareMeetings()
        let rows = ((try? String(contentsOfFile: logPath, encoding: .utf8)) ?? "")
            .split(separator: "\n").joined(separator: ",")
        // Tonight's day postcard (written by the clawd-day-postcard routine): opens once, after the evening check-in.
        let card = dataDir + "/daycards/" + today() + ".html"
        if UserDefaults.standard.string(forKey: "cardShown") != today(), FileManager.default.fileExists(atPath: card),
           rows.contains("\"date\":\"\(today())\"") && rows.split(separator: "}").contains(where: { $0.contains("\"date\":\"\(today())\"") && $0.contains("\"slot\":\"pm\"") }) {
            UserDefaults.standard.set(today(), forKey: "cardShown"); showBriefing(card); usage("daycard:open")
        }
        // Photos are <place>-n.jpg in the app's Resources; the page picks today's from the current postcard place.
        let photos = ((try? FileManager.default.contentsOfDirectory(atPath: res.path)) ?? []).filter { $0.hasSuffix(".jpg") }.sorted()
        let insight = (try? String(contentsOfFile: insightPath, encoding: .utf8))?
            .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let state: [String: Any] = ["today": today(), "calendar": calendar, "events": events(),
                                    "focus": todaysFocus, "nextWeek": nextWeek, "drawerOpen": drawerOpen, "insight": insight, "photos": photos]
        // JSON files pass through as-is, but only if they parse: a half-written file must not blank the card.
        func raw(_ path: String, _ empty: String) -> String {
            guard let d = FileManager.default.contents(atPath: path), (try? JSONSerialization.jsonObject(with: d)) != nil else { return empty }
            return String(data: d, encoding: .utf8) ?? empty
        }
        let wins = ((try? String(contentsOfFile: winsPath, encoding: .utf8)) ?? "").split(separator: "\n").joined(separator: ",")
        // Chats waiting on her answer (~/.claude/hooks/waiting.py), for the drawer's "needs you". Only lines that parse: a half-written one must not blank the card.
        let waiting = ((try? String(contentsOfFile: dataDir + "/waiting.jsonl", encoding: .utf8)) ?? "").split(separator: "\n")
            .filter { (try? JSONSerialization.jsonObject(with: Data($0.utf8))) != nil }.joined(separator: ",")
        let json = String(data: try! JSONSerialization.data(withJSONObject: state), encoding: .utf8)!
        web.evaluateJavaScript("""
            render(Object.assign(\(json), {rows: [\(rows)], wins: [\(wins)], waiting: [\(waiting)], projects: \(raw(projectsPath, "[]")),
              drop: \(raw(dropPath, "null")), postcards: \(raw(postcardsPath, "[]")), quotes: \(quotes),
              review: \(raw(dataDir + "/learning-review.json", "null")), day: \(raw(dataDir + "/day/" + today() + ".json", "null")),
              front: \(raw(dataDir + "/front-page/" + today() + ".json", "null")), settings: \(raw(dataDir + "/settings.json", "{}"))}))
            """)
    }

    // A chat link still works if the Claude app has the chat and it isn't archived (its own session file says so).
    func chatIsLive(_ link: String) -> Bool {
        guard let r = link.range(of: "local_[0-9a-f-]+$", options: .regularExpression) else { return false }
        let root = home + "/Library/Application Support/Claude/claude-code-sessions", fm = FileManager.default
        for a in (try? fm.contentsOfDirectory(atPath: root)) ?? [] {
            for b in (try? fm.contentsOfDirectory(atPath: root + "/" + a)) ?? [] {
                if let d = fm.contents(atPath: "\(root)/\(a)/\(b)/\(link[r]).json"), let o = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] {
                    return o["isArchived"] as? Bool != true
                }
            }
        }
        return false
    }

    // Only Claude session links and folders in your home directory: the project file is data, not something to trust.
    func open(_ target: String) {
        if target.range(of: "^claude://claude\\.ai/epitaxy/local_[0-9a-f-]+$", options: .regularExpression) != nil, let u = URL(string: target) {
            NSWorkspace.shared.open(u)
        } else if target.range(of: "^http://(localhost|127\\.0\\.0\\.1):[0-9]+(/|$)", options: .regularExpression) != nil, let u = URL(string: target) { // her own local apps, e.g. the performance app (2 Nov)
            NSWorkspace.shared.open(u)
        } else if target.hasPrefix(home + "/"), FileManager.default.fileExists(atPath: target) {
            NSWorkspace.shared.open(URL(fileURLWithPath: target))
        } else if target.hasPrefix("https://"), let u = URL(string: target), u.host != nil { // the paper's walkthroughs, sources and WhatsApp share links (wa.me), in her browser (approved 30 Oct)
            NSWorkspace.shared.open(u)
        }
    }

    // The drawer grows the window downwards from the card's top edge (or upwards if it would run off the bottom).
    // Day setup panel: the window grows to the right, and only shifts left if it would run off the screen (back on close).
    // Morning briefing: ~/.checkin/briefing.html in a panel joined to the card's right edge (left if there's no room).
    // Rebuilds the briefing from the latest projects, routine outputs and calendar (make_briefing.py), then shows it.
    func openBriefing() {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: home + "/.checkin/venv/bin/python")
        p.arguments = [res.appendingPathComponent("make_briefing.py").path]
        p.terminationHandler = { _ in DispatchQueue.main.async { self.showBriefing() } }
        do { try p.run() } catch { showBriefing() } // can't rebuild: show the last one
    }
    // The projects page (the ridge): rebuilt from projects.json and mine.json each time it opens, in the same panel as the paper.
    func openProjects() {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: home + "/.checkin/venv/bin/python")
        p.arguments = [res.appendingPathComponent("make_projects.py").path]
        p.terminationHandler = { _ in DispatchQueue.main.async { self.showBriefing(dataDir + "/projects.html") } }
        do { try p.run() } catch { showBriefing(dataDir + "/projects.html") }
    }
    func showBriefing(_ path: String? = nil) { // the day postcard uses the same panel
        let path = path ?? dataDir + "/briefing.html"
        guard FileManager.default.fileExists(atPath: path) else { return }
        web.evaluateJavaScript("closeSide()") // day setup uses the same spot
        let bw: CGFloat = path.hasSuffix("/briefing.html") ? 420 : 620, f = win.frame, vf = win.screen?.visibleFrame ?? NSScreen.main!.visibleFrame
        let x = f.minX + W + 12 + bw <= vf.maxX ? f.minX + W + 12 : f.minX - 12 - bw
        let frame = NSRect(x: x, y: f.minY, width: bw, height: f.height)
        if brief == nil {
            let p = Panel(contentRect: frame, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
            p.isOpaque = false; p.backgroundColor = .clear; p.hasShadow = false
            p.level = win.level; p.collectionBehavior = win.collectionBehavior
            let cfg = WKWebViewConfiguration(); cfg.userContentController.add(self, name: "checkin")
            let v = Web(frame: NSRect(origin: .zero, size: frame.size), configuration: cfg)
            v.setValue(false, forKey: "drawsBackground"); v.autoresizingMask = [.width, .height]
            p.contentView = v; brief = p
        }
        brief!.setFrame(frame, display: true)
        (brief!.contentView as? Web)?.loadFileURL(URL(fileURLWithPath: path), allowingReadAccessTo: URL(fileURLWithPath: dataDir))
        win.addChildWindow(brief!, ordered: .above)
        brief!.orderFrontRegardless(); brief!.makeKey()
        if path.hasSuffix("/briefing.html") { UserDefaults.standard.set(today(), forKey: "briefShown"); usage("briefing:open") }
    }
    // "Bosun got it": Bosun's chat watches feedback.jsonl (fb_watch.sh) and writes the id to feedback-ack.jsonl as it lands there.
    // Both pages hear fbAck(id, true) then, or fbAck(id, false) after two minutes with no receipt (the line stays saved for him).
    func watchAck(_ id: String, tries: Int = 60) {
        let ack = ((try? String(contentsOfFile: dataDir + "/front-page/feedback-ack.jsonl", encoding: .utf8)) ?? "").contains("\"" + id + "\"")
        if ack || tries == 0 {
            let js = "window.fbAck && fbAck(\"\(id)\", \(ack))"
            web.evaluateJavaScript(js); (brief?.contentView as? Web)?.evaluateJavaScript(js)
            return
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { self.watchAck(id, tries: tries - 1) }
    }
    func hhmm() -> String { let f = DateFormatter(); f.dateFormat = "HH:mm"; return f.string(from: Date()) }
    // Test hook: a script dropped in ~/.checkin/test/run.js runs in the card ("//card") or the briefing ("//brief"), and a real
    // snapshot of that page is saved next to it. Only for checking the installed app; the folder doesn't exist otherwise.
    func runTest() {
        let dir = dataDir + "/test", fm = FileManager.default
        guard let js = try? String(contentsOfFile: dir + "/run.js", encoding: .utf8) else { return }
        try? fm.removeItem(atPath: dir + "/run.js")
        let n = String(Int(Date().timeIntervalSince1970 * 1000))
        let target = js.hasPrefix("//brief") ? (brief?.contentView as? Web) : web
        guard let w = target else { try? "no briefing open".write(toFile: dir + "/out-\(n).txt", atomically: true, encoding: .utf8); return }
        w.evaluateJavaScript(js) { r, e in
            try? "\(r ?? "")\(e.map { " ERROR " + "\($0)" } ?? "")".write(toFile: dir + "/out-\(n).txt", atomically: true, encoding: .utf8)
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) {
                w.takeSnapshot(with: nil) { img, _ in
                    if let img = img, let t = img.tiffRepresentation, let b = NSBitmapImageRep(data: t), let png = b.representation(using: .png, properties: [:]) {
                        try? png.write(to: URL(fileURLWithPath: dir + "/shot-\(n).png"))
                    }
                }
            }
        }
    }
    func closeBriefing() { if let b = brief { win.removeChildWindow(b); b.orderOut(nil) } }

    func setSide(_ open: Bool) {
        guard open != sideOpen else { return }
        sideOpen = open
        let f = win.frame, vf = (win.screen ?? NSScreen.main!).visibleFrame
        var x = f.minX
        if open { if f.minX + width > vf.maxX { xBeforeSide = f.minX; x = vf.maxX - width } }
        else if let back = xBeforeSide { x = back; xBeforeSide = nil }
        resizing = true
        win.setFrame(NSRect(x: x, y: f.minY, width: width, height: f.height), display: true)
        resizing = false
    }

    func setDrawer(_ open: Bool) {
        drawerOpen = open; UserDefaults.standard.set(open, forKey: "drawer")
        let f = win.frame, h = windowHeight(open), vf = (win.screen ?? NSScreen.main!).visibleFrame
        resizing = true
        win.setFrame(NSRect(x: f.minX, y: max(vf.minY, f.maxY - h), width: width, height: h), display: true)
        resizing = false
    }

    // An agent job opens a NEW Claude Code chat in the project's folder (claude://code/new takes ?q= and ?folder=),
    // starting from the project's handover instead of the old chat's whole history. The text is also copied, in case
    // the chat opens empty. Everything comes from projects.json here, never from the page.
    // With a task (a to-do's index), the new chat is for that one to-do instead of the agent job: you work in it.
    func startJob(_ id: String, task: Int? = nil) {
        guard let d = FileManager.default.contents(atPath: projectsPath),
              let list = (try? JSONSerialization.jsonObject(with: d)) as? [[String: Any]],
              let p = list.first(where: { $0["id"] as? String == id }) else { return }
        let todos = (p["todos"] as? [[String: Any]]) ?? []
        let job: String
        if let j = task { guard j >= 0, j < todos.count, let t = todos[j]["t"] as? String else { return }; job = "Work on this with me: \(t)" }
        else { guard let a = p["agent_job"] as? String, !a.isEmpty else { return }; job = a }
        let str = { (k: String) in (p[k] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines) }
        let open = ((p["todos"] as? [[String: Any]]) ?? []).filter { $0["done"] as? Bool != true }.compactMap { $0["t"] as? String }
        var handover = str("handover")
        let mine = (((try? JSONSerialization.jsonObject(with: FileManager.default.contents(atPath: minePath) ?? Data())) as? [String: [String: Any]]) ?? [:])[id] ?? [:]
        let herNote = ((mine["note"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines) // her note for the agents comes first
        if handover.isEmpty { // built from the project's notes until a chat writes a proper handover
            handover = ["Where it stands: \(str("state"))", "Next step: \(str("next"))",
                        open.isEmpty ? "" : "Open to-dos: " + open.joined(separator: "; "), "Where it lives: \(str("where"))",
                        str("session_link").isEmpty ? "" : "Last chat: \(str("session_link"))"].filter { !$0.hasSuffix(": ") && !$0.isEmpty }.joined(separator: "\n")
        }
        let text = """
            \(task == nil ? "Agent job" : "Task chat") for \(str("name")) (\(str("area"))). This is a fresh chat: start from the handover, not from memory.

            \(herNote.isEmpty ? "" : "My note for this project (follow it): \(herNote)\n\n")Handover from the last chat (\(str("last_touched"))):
            \(handover)

            Your job:
            \(job)

            Follow your agent playbook: nothing that publishes, sends, spends or deletes; work inside the project folder. When you're done, say in a few lines what you did and what I should check, then run the track skill to update this project.
            """
        var folder = str("folder")
        var isDir: ObjCBool = false
        if !(folder.hasPrefix(home + "/") && FileManager.default.fileExists(atPath: folder, isDirectory: &isDir) && isDir.boolValue) { folder = home }
        var c = URLComponents(string: "claude://code/new")!
        c.queryItems = [URLQueryItem(name: "q", value: String(text.prefix(14000))), URLQueryItem(name: "folder", value: folder)]
        NSPasteboard.general.clearContents(); NSPasteboard.general.setString(text, forType: .string)
        if let u = c.url { NSWorkspace.shared.open(u) }
    }

    // The briefing's choices: kept as today's day file (the card reads its plan), then applied by save_briefing.py.
    func saveDay(_ plan: [String: Any]) {
        try? FileManager.default.createDirectory(atPath: dataDir + "/day", withIntermediateDirectories: true)
        let path = dataDir + "/day/" + today() + ".json"
        var plan = plan; plan["date"] = today()
        writeJSON(plan, path)
        let p = Process()
        p.executableURL = URL(fileURLWithPath: home + "/.checkin/venv/bin/python")
        p.arguments = [res.appendingPathComponent("save_briefing.py").path, path]
        p.terminationHandler = { _ in DispatchQueue.main.async { self.push() } }
        try? p.run()
    }

    // Edits from the card: status (track / skip / done) and the to-do list, checked before they touch the file.
    func patchProject(_ id: String, _ ch: [String: Any]) { patchFile(projectsPath, wins: winsPath, id: id, ch); push() }

    // MARK: phone. Nothing happens until Scriptable is installed on the phone and its iCloud folder shows up here.
    var lastSnap: [String: Any]? // resent if the phone folder appears (or loses phone.json) after it was made
    func phoneSnapshot(_ snap: [String: Any]) {
        lastSnap = snap
        guard FileManager.default.fileExists(atPath: phoneRoot) else { return }
        try? FileManager.default.createDirectory(atPath: phoneDir + "/inbox", withIntermediateDirectories: true)
        writeJSON(snap, phoneDir + "/phone.json")
        // A small copy of today's photo, made only when the photo changes.
        let ud = UserDefaults.standard
        if let name = snap["photo"] as? String, name.hasSuffix(".jpg"), !name.contains("/"), ud.string(forKey: "phonePhoto") != name || !FileManager.default.fileExists(atPath: phoneDir + "/photo.jpg") {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/sips")
            p.arguments = ["-Z", "900", res.appendingPathComponent(name).path, "--out", phoneDir + "/photo.jpg"]
            p.standardOutput = FileHandle.nullDevice; p.standardError = FileHandle.nullDevice
            if (try? p.run()) != nil { ud.set(name, forKey: "phonePhoto") }
        }
    }

    func phoneImport() {
        let fm = FileManager.default, ud = UserDefaults.standard
        guard fm.fileExists(atPath: phoneRoot) else { return }
        // Installs Clawd.js into Scriptable, again after each rebuild or if it's deleted there.
        if let s = fm.contents(atPath: res.appendingPathComponent("Clawd.js").path),
           ud.data(forKey: "phoneScript") != s || !fm.fileExists(atPath: phoneRoot + "/Clawd.js") {
            if (try? s.write(to: URL(fileURLWithPath: phoneRoot + "/Clawd.js"), options: .atomic)) != nil { ud.set(s, forKey: "phoneScript") }
        }
        if let snap = lastSnap, !fm.fileExists(atPath: phoneDir + "/phone.json") { phoneSnapshot(snap) }
        let inbox = phoneDir + "/inbox"
        for f in (try? fm.contentsOfDirectory(atPath: inbox)) ?? [] {
            if f.hasPrefix("."), f.hasSuffix(".icloud") { // not on this Mac yet: ask iCloud for it, pick it up next pass
                try? fm.startDownloadingUbiquitousItem(at: URL(fileURLWithPath: inbox + "/" + f.dropFirst().dropLast(7)))
                continue
            }
            guard f.hasSuffix(".json") else { continue }
            if let d = fm.contents(atPath: inbox + "/" + f), let r = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] { logPhoneRow(r) }
            try? fm.removeItem(atPath: inbox + "/" + f)
        }
    }

    // A check-in made on the phone, checked before it reaches the log. Dropped if that slot is already logged.
    func logPhoneRow(_ r: [String: Any]) {
        let scale = { (k: String) -> Int? in (r[k] as? Int).flatMap { (1...5).contains($0) ? $0 : nil } }
        guard let date = r["date"] as? String, date.range(of: "^\\d{4}-\\d{2}-\\d{2}$", options: .regularExpression) != nil,
              let slot = r["slot"] as? String, ["am", "pm"].contains(slot),
              let time = r["time"] as? String, time.range(of: "^\\d{2}:\\d{2}$", options: .regularExpression) != nil,
              let e = scale("energy"), let m = scale("mood"), let mo = scale("motivation") else { return }
        let lines = ((try? String(contentsOfFile: logPath, encoding: .utf8)) ?? "").split(separator: "\n")
        if lines.contains(where: { $0.contains("\"date\":\"\(date)\"") && $0.contains("\"slot\":\"\(slot)\"") }) { return }
        var row: [String: Any] = ["date": date, "time": time, "slot": slot, "energy": e, "mood": m, "motivation": mo, "source": "phone"]
        if let f = scale("focus") { row["focus"] = f } // added 19 Oct; older phone scripts don't send it
        for k in ["mission", "drained", "best"] { if let s = r[k] as? String { row[k] = String(s.prefix(120)) } }
        if let md = r["mission_done"] as? String, ["done", "partly", "no"].contains(md) { row["mission_done"] = md }
        if date == today() { row["meeting_hours"] = meetingHours() }
        guard let d = try? JSONSerialization.data(withJSONObject: row, options: [.sortedKeys]) else { return }
        append(String(data: d, encoding: .utf8)!, to: logPath)
        if date == today(), let pet = r["pet"] as? String, ["nap:", "cheer:", "lap:"].contains(where: { pet.hasPrefix($0) }) { tell(String(pet.prefix(80))) }
    }

    // ponytail: overlapping meetings double-count; merge intervals if the numbers start to matter
    func meetingHours() -> Double {
        let mins = events().reduce(0) { $0 + max(0, ($1["e"] as? Int ?? 0) - ($1["s"] as? Int ?? 0)) }
        return (Double(mins) / 6).rounded() / 10
    }

    func tell(_ s: String) {
        try? FileManager.default.createDirectory(atPath: petDir, withIntermediateDirectories: true)
        try? s.write(toFile: petDir + "/inbox", atomically: true, encoding: .utf8)
    }

    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        guard var row = m.body as? [String: Any] else { return }
        if let nudge = row["nudge"] as? String {
            if let key = row["key"] as? String { // today's once-only nudges, remembered across restarts
                let ud = UserDefaults.standard
                var sent = ud.stringArray(forKey: "nudgesSent") ?? []
                if sent.contains(key) { return }
                sent.append(key); ud.set(Array(sent.suffix(60)), forKey: "nudgesSent")
            }
            tell(nudge); return
        }
        if let snap = row["phone"] as? [String: Any] { phoneSnapshot(snap); return }
        if let pts = row["clock"] as? [[Double]] { // clock digits in the card (CSS px from its top-left) -> screen points for Clawd's hop
            let f = win.frame
            tell("hop:" + pts.filter { $0.count == 2 }.map { "\(Int(f.minX + $0[0])),\(Int(f.maxY - $0[1]))" }.joined(separator: ";")); return
        }
        if let plan = row["dayplan"] as? [String: Any] { saveDay(plan); return }
        if let e = row["dayEdit"] as? [String: Any], let t = e["t"] as? String { editDay(dataDir + "/day/" + today() + ".json", t, e["nt"] as? String, gone: e["gone"] as? Bool ?? false); push(); return }
        if row["eveClosed"] as? String == today() { markClosed(dataDir + "/day/" + today() + ".json"); push(); return } // the evening close is finished
        if let b = row["briefing"] as? String { b == "open" ? openBriefing() : closeBriefing(); return }
        if let target = row["open"] as? String { open(target); return }
        if let tk = row["task"] as? [String: Any], let id = tk["id"] as? String, let j = tk["j"] as? Int { usage("task:" + id); if let l = tk["link"] as? String, chatIsLive(l) { open(l) } else { startJob(id, task: j) }; return } // a to-do's ↗: a new chat for it, with the handover
        if let id = row["job"] as? String { usage("job:" + id); startJob(id); return } // an agent job from day setup: a new chat with handover + brief
        if let c = row["copy"] { // an agent brief from day setup, pasted by you into its chat; never falls through to the log
            if let text = c as? String { NSPasteboard.general.clearContents(); NSPasteboard.general.setString(String(text.prefix(2000)), forType: .string) }
            return
        }
        if let d = row["drawer"] as? String { if d == "open" { usage("drawer") }; setDrawer(d == "open"); return }
        if let sd = row["side"] as? String { if sd == "open" { usage("setup") }; setSide(sd == "open"); return }
        if let u = row["usage"] as? String { usage(u); return }
        // Supply drop (Clawd reads it for the day's sticker), diary line (Clawd shows it on hover), postcards.
        if let drop = row["drop"] as? [String: Any] { writeJSON(drop, dropPath); push(); return }
        if let fb = row["feedback"] as? [String: Any], let t = fb["t"] as? String, !t.isEmpty { // "Tell Bosun": the morning sort messages it to him (front_page.py picks)
            let id = (fb["id"] as? String).map { String($0.prefix(40)) } ?? UUID().uuidString
            let line: [String: Any] = ["id": id, "date": today(), "time": hhmm(), "kind": "feedback", "screen": fb["screen"] as? String ?? "", "item": fb["item"] as? String ?? "", "t": String(t.prefix(1000)), "status": "for Bosun"]
            try? FileManager.default.createDirectory(atPath: dataDir + "/front-page", withIntermediateDirectories: true)
            if let d = try? JSONSerialization.data(withJSONObject: line, options: [.sortedKeys]), let s = String(data: d, encoding: .utf8) {
                let p = dataDir + "/front-page/feedback.jsonl"
                if !FileManager.default.fileExists(atPath: p) { FileManager.default.createFile(atPath: p, contents: nil) }
                append(s, to: p)
                watchAck(id)
            }
            return
        }
        if let line = row["diary"] as? String {
            var diary = ((try? JSONSerialization.jsonObject(with: FileManager.default.contents(atPath: diaryPath) ?? Data())) as? [String: String]) ?? [:]
            diary[today()] = String(line.prefix(240))
            for k in diary.keys.sorted().dropLast(14) { diary[k] = nil } // keep two weeks
            writeJSON(diary, diaryPath); return
        }
        if let card = row["postcard"] as? [String: Any] {
            let all = ((try? JSONSerialization.jsonObject(with: FileManager.default.contents(atPath: postcardsPath) ?? Data())) as? [Any]) ?? []
            writeJSON(all + [card], postcardsPath); push(); return
        }
        if let id = row["project"] as? String, let ch = row["patch"] as? [String: Any] { patchProject(id, ch); return }
        if let mn = row["mine"] as? [String: Any], let id = mn["id"] as? String, let f = mn["field"] as? String { patchMine(minePath, id: id, field: f, mn["value"]); push(); return } // the projects page: her line, note or place
        if row["projects"] as? String == "open" { usage("projects:open"); openProjects(); return }
        if let slot = row["slot"] as? String { // one am and one pm row a day: the briefing and the quick form can't both log
            let lines = ((try? String(contentsOfFile: logPath, encoding: .utf8)) ?? "").split(separator: "\n")
            if lines.contains(where: { $0.contains("\"date\":\"\(today())\"") && $0.contains("\"slot\":\"\(slot)\"") }) { push(); return }
        }
        guard row["slot"] is String else { return } // only a check-in logs; anything else unrecognised is ignored, never a stray row
        if let pet = row.removeValue(forKey: "pet") as? String { tell(pet) }
        let t = DateFormatter(); t.dateFormat = "HH:mm"
        row["date"] = today(); row["time"] = t.string(from: Date())
        row["meeting_hours"] = meetingHours()
        guard let d = try? JSONSerialization.data(withJSONObject: row, options: [.sortedKeys]),
              let line = String(data: d, encoding: .utf8) else { return }
        append(line, to: logPath)
        push()
    }
}

// The evening close is done: today's day file (fresh read, atomic write) gets eveClosed = the time, keeping everything else.
// An edit on any screen reaches today's plan too (Anne, 30 Oct: changes write to the source): a reworded task keeps its slot
// with her words, a deleted or moved one leaves today's plan. The mission follows a rename.
func editDay(_ path: String, _ t: String, _ nt: String?, gone: Bool) {
    guard var day = FileManager.default.contents(atPath: path).flatMap({ try? JSONSerialization.jsonObject(with: $0) }) as? [String: Any] else { return }
    var plan = (day["plan"] as? [[String: Any]]) ?? []
    if gone { plan.removeAll { $0["t"] as? String == t && $0["meet"] as? Bool != true } }
    else if let nt = nt { plan = plan.map { var x = $0; if x["t"] as? String == t { x["t"] = nt }; return x } }
    day["plan"] = plan
    if let nt = nt, !gone, day["mission"] as? String == t { day["mission"] = nt }
    if let d = try? JSONSerialization.data(withJSONObject: day, options: [.prettyPrinted, .sortedKeys]) { try? d.write(to: URL(fileURLWithPath: path), options: .atomic) }
}
func markClosed(_ path: String) {
    try? FileManager.default.createDirectory(atPath: (path as NSString).deletingLastPathComponent, withIntermediateDirectories: true)
    var day = (FileManager.default.contents(atPath: path).flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]) ?? [:]
    let f = DateFormatter(); f.dateFormat = "HH:mm"
    day["date"] = today(); day["eveClosed"] = f.string(from: Date())
    if let d = try? JSONSerialization.data(withJSONObject: day, options: [.prettyPrinted, .sortedKeys]) { try? d.write(to: URL(fileURLWithPath: path), options: .atomic) }
}

// One project's change, on a fresh read of projects.json, written back atomically. A file function so the self-check can run it on a copy.
func patchFile(_ path: String, wins: String, id: String, _ ch: [String: Any]) {
let append = { (line: String, p: String) in
    if let h = FileHandle(forWritingAtPath: p) { h.seekToEndOfFile(); h.write((line + "\n").data(using: .utf8)!); h.closeFile() }
    else { try? (line + "\n").write(toFile: p, atomically: true, encoding: .utf8) }
}
    guard let d = FileManager.default.contents(atPath: path),
          var list = (try? JSONSerialization.jsonObject(with: d)) as? [[String: Any]],
          let i = list.firstIndex(where: { $0["id"] as? String == id }) else { return }
    if let st = ch["status"] as? String, ["tracked", "skipped", "done", "paused", "stopped"].contains(st) {
        list[i]["status"] = st
        if st == "done" { list[i]["closed"] = today() } // the Friday learning review looks for projects closed this week
        if st == "tracked" && !(list[i]["last_touched"] is String) { list[i]["last_touched"] = today() } // starts the quiet clock
    }
    // This week's picks: the Monday of the week it's active for, or "" to unpick.
    if let w = ch["active_week"] as? String, w.isEmpty || w.range(of: "^\\d{4}-\\d{2}-\\d{2}$", options: .regularExpression) != nil {
        list[i]["active_week"] = w
    }
    if let nm = (ch["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !nm.isEmpty { list[i]["name"] = String(nm.prefix(60)) } // her name for it (the scan only names new entries)
    if let n = (ch["next"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !n.isEmpty { // your correction of the next step
        list[i]["next"] = String(n.prefix(200)); list[i]["last_touched"] = today()
    }
    if let op = ch["wait"] as? [String: Any] { // one waiting item (who + what) on the fresh list: still waiting, it arrived, or drop
        let r = applyWait(list[i], op)
        list[i] = r
    }
    if let op = ch["todo"] as? [String: Any] { // one to-do by its text, on the list just read from disk: nothing the scan added meanwhile is lost
        let r = applyTodo((list[i]["todos"] as? [[String: Any]]) ?? [], op)
        list[i]["todos"] = r.list
        if let w = r.won, let d = try? JSONSerialization.data(withJSONObject: ["date": today(), "project": id, "t": String(w.prefix(100))], options: [.sortedKeys]) {
            append(String(data: d, encoding: .utf8)!, wins) // a newly done to-do is a win, as with a tick in the drawer
        }
        let onlyChecked = ((op["set"] as? [String: Any])?.keys.map { $0 } ?? []) == ["checked"]
        if !onlyChecked { list[i]["last_touched"] = today() } // "still live" isn't progress: the project doesn't look moved
    }
    if let todos = ch["todos"] as? [[String: Any]] {
        let before = Set(((list[i]["todos"] as? [[String: Any]]) ?? []).filter { $0["done"] as? Bool == true }.compactMap { $0["t"] as? String })
        list[i]["todos"] = todos.compactMap(cleanTodo)
        // Every newly ticked to-do is a win: a dust bunny on the drawer, a line in Clawd's diary. A dropped one isn't.
        for t in todos where t["done"] as? Bool == true && t["dropped"] == nil {
            if let text = t["t"] as? String, !before.contains(text),
               let d = try? JSONSerialization.data(withJSONObject: ["date": today(), "project": id, "t": String(text.prefix(100))], options: [.sortedKeys]) {
                append(String(data: d, encoding: .utf8)!, wins)
            }
        }
        list[i]["last_touched"] = today() // ticking things off counts as touching the project
    }
    if let out = try? JSONSerialization.data(withJSONObject: list, options: [.prettyPrinted, .sortedKeys]) {
        try? out.write(to: URL(fileURLWithPath: path), options: .atomic)
    }
}

// One of her own fields for one project in mine.json, on a fresh read, written back atomically. Empty text clears it.
func patchMine(_ path: String, id: String, field: String, _ value: Any?) {
    guard !id.isEmpty, ["line", "note", "place"].contains(field) else { return }
    var all = ((try? JSONSerialization.jsonObject(with: FileManager.default.contents(atPath: path) ?? Data())) as? [String: [String: Any]]) ?? [:]
    var p = all[id] ?? [:]
    if field == "place" { if let v = value as? Double, v >= 0, v <= 1 { p["place"] = v } else { p["place"] = nil } }
    else if let t = (value as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !t.isEmpty { p[field] = String(t.prefix(field == "note" ? 1000 : 200)) }
    else { p[field] = nil }
    all[id] = p.isEmpty ? nil : p
    if let out = try? JSONSerialization.data(withJSONObject: all, options: [.prettyPrinted, .sortedKeys]) { try? out.write(to: URL(fileURLWithPath: path), options: .atomic) }
}

// One to-do from the page, kept to known fields. Before 28 Oct only t, done and due survived, so any tick stripped
// the level (stage), the source id (src) and the chat link (link) from every to-do on that project.
let isDate = { (v: Any?) -> String? in (v as? String).flatMap { $0.range(of: "^\\d{4}-\\d{2}-\\d{2}$", options: .regularExpression) != nil ? $0 : nil } }
func cleanTodo(_ t: [String: Any]) -> [String: Any]? {
    guard let text = t["t"] as? String, let done = t["done"] as? Bool else { return nil }
    var out: [String: Any] = ["t": String(text.prefix(500)), "done": done] // never cut her words (Anne, 30 Oct: 100 cut tasks mid-word)
    for k in ["why", "parked", "to", "was_t"] { if let v = t[k] as? String, !v.isEmpty { out[k] = String(v.prefix(300)) } } // Bosun's notes on a to-do survive a tick
    for k in ["due", "planned", "dropped", "checked", "added"] { if let d = isDate(t[k]) { out[k] = d } } // due: the deadline; planned: on that day's list; dropped: closed without doing; checked: "still live" at the evening close
    if let st = t["stage"] as? String, ["make", "publish", "admin", "waiting"].contains(st) { out["stage"] = st }
    if let src = t["src"] as? String, !src.isEmpty { out["src"] = String(src.prefix(80)) }
    if let l = t["link"] as? String, l.hasPrefix("claude://") { out["link"] = String(l.prefix(300)) }
    return out
}
// One change to one to-do, matched by text (the open, planned copy first, as the page's findTodo). Ops:
// {add: {t, ...}} appends unless an open one has that text; {t, was, set: {done, planned, dropped}} changes it ("" clears a date).
// Returns the new list and the text of a to-do that just became done (a win), unless it was dropped.
func applyTodo(_ todos: [[String: Any]], _ op: [String: Any]) -> (list: [[String: Any]], won: String?) {
    var list = todos
    if var add = op["add"] as? [String: Any] {
        if add["added"] == nil { add["added"] = today() } // each to-do's own clock for the "still live?" check
        guard let c = cleanTodo(add) else { return (list, nil) }
        if let k = list.firstIndex(where: { $0["t"] as? String == c["t"] as? String && $0["done"] as? Bool != true }) {
            if let d = c["planned"] { list[k]["planned"] = d } // already there: put it on that day's list
        } else { list.append(c) }
        return (list, nil)
    }
    if op["reset"] as? Bool == true { // "new cycle": every to-do open again, on the fresh list
        return (list.compactMap { var x = $0; x["done"] = false; return cleanTodo(x) }, nil)
    }
    guard let t = op["t"] as? String, let set = op["set"] as? [String: Any] else { return (list, nil) }
    let was = op["was"] as? Bool
    let state = { (k: Int) in list[k]["done"] as? Bool ?? false }
    // Only a copy in the state she saw: if it was done or reopened elsewhere meanwhile, nothing changes.
    let idx = list.indices.filter { list[$0]["t"] as? String == t && (was == nil || state($0) == was!) }
    // The row she tapped (j) when it still holds that to-do; else the planned copy, then the first.
    let hint = (op["j"] as? Int).flatMap { idx.contains($0) ? $0 : nil }
    guard let j = hint ?? idx.first(where: { list[$0]["planned"] != nil }) ?? idx.first else { return (list, nil) }
    var x = list[j]
    let before = x["done"] as? Bool == true
    if let d = set["done"] as? Bool { x["done"] = d }
    for k in ["planned", "dropped", "due", "checked"] { if let v = set[k] as? String { x[k] = v.isEmpty ? nil : v } }
    if let nt = set["t"] as? String, !nt.trimmingCharacters(in: .whitespaces).isEmpty, nt != t { x["was_t"] = t; x["t"] = nt; x["src"] = x["src"] ?? "anne" } // her own words, edited on any screen
    if let st = set["stage"] as? String { x["stage"] = st }
    if set["src"] as? String == "anne", x["src"] == nil || x["src"] as? String == "bosun-pick" { x["src"] = "anne" } // she edited it herself: hers now, never over a routine's own id (2 Nov)
    guard let c = cleanTodo(x) else { return (list, nil) }
    list[j] = c
    let won = !before && c["done"] as? Bool == true && c["dropped"] == nil ? t : nil
    return (list, won)
}

// A "still true?" answer on one waiting item, matched by who and what. checked: still waiting (dated today).
// arrived: the entry goes, and the step she takes when it lands (`then`) becomes a to-do planned for `plan` and the project's next step.
// drop: the entry goes. An entry the scan already removed means nothing changes.
func applyWait(_ project: [String: Any], _ op: [String: Any]) -> [String: Any] {
    var p = project
    guard let who = op["who"] as? String, let what = op["what"] as? String, let act = op["act"] as? String,
          var ws = p["waiting_on"] as? [[String: Any]] else { return p }
    let live = ws.indices.filter { ws[$0]["dropped"] == nil }
    // who and what; if the scan reworded `what`, the only live entry for that who
    let same = live.filter { ws[$0]["who"] as? String == who }
    guard let k = live.first(where: { ws[$0]["who"] as? String == who && ws[$0]["what"] as? String == what }) ?? (same.count == 1 ? same[0] : nil) else { return p }
    let day = isDate(op["today"]) ?? today()
    switch act {
    case "checked": ws[k]["checked"] = day // not progress: last_touched stays
    case "arrived":
        let then = ((op["then"] as? String) ?? (ws[k]["then"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let w = (ws[k]["what"] as? String) ?? what
        ws.remove(at: k)
        if !then.isEmpty {
            var todo: [String: Any] = ["t": String(then.prefix(100)), "done": false, "src": "wait"]
            if let d = isDate(op["plan"]) { todo["planned"] = d }
            p["todos"] = applyTodo((p["todos"] as? [[String: Any]]) ?? [], ["add": todo]).list
            p["next"] = String(then.prefix(200))
        }
        // The state no longer says "waiting", so the scan doesn't put the entry back and the briefing stops calling the project waiting.
        if ws.allSatisfy({ $0["dropped"] != nil }), ((p["state"] as? String) ?? "").lowercased().prefix(60).contains("wait") { p["state"] = String("\(who) came back on \(w). Next: \(then.isEmpty ? "pick it up" : then)".prefix(300)) }
        p["last_touched"] = day
    case "drop":
        ws[k]["dropped"] = day // kept with a date, as dropped to-dos are, and skipped by every reader
        if ws.allSatisfy({ $0["dropped"] != nil }), ((p["state"] as? String) ?? "").lowercased().prefix(60).contains("wait") { p["state"] = String("No longer waiting on \(who).".prefix(300)) } // or the briefing still calls it waiting
    default: return p
    }
    p["waiting_on"] = ws
    return p
}

// Self-check: Checkin --test-mine. Her pause lands in projects.json; her line, note and place live in mine.json and survive the
// nightly scan rewriting projects.json; the Monday paper's save (save_briefing.py) only touches tracked projects, so a pause stands.
if CommandLine.arguments.contains("--test-mine") {
    let dir = NSTemporaryDirectory() + "checkin-mine-\(getpid())", pj = dir + "/projects.json", mj = dir + "/mine.json", w = dir + "/wins.jsonl"
    try? FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
    let put = { (o: Any, f: String) in try! JSONSerialization.data(withJSONObject: o).write(to: URL(fileURLWithPath: f)) }
    let get = { (f: String) in try! JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: f))) }
    put([["id": "web", "name": "Website optimisation", "status": "tracked", "next": "Check Webflow"]], pj)
    patchFile(pj, wins: w, id: "web", ["status": "paused", "name": "Site speed"])
    var p = (get(pj) as! [[String: Any]])[0]
    precondition(p["status"] as? String == "paused" && p["name"] as? String == "Site speed")
    patchFile(pj, wins: w, id: "web", ["status": "archived"]); p = (get(pj) as! [[String: Any]])[0]
    precondition(p["status"] as? String == "paused") // only her five words
    patchMine(mj, id: "web", field: "note", "Leave the fonts alone"); patchMine(mj, id: "web", field: "line", "Fix the two slow scripts")
    patchMine(mj, id: "web", field: "place", 0.3); patchMine(mj, id: "web", field: "evil", "x"); patchMine(mj, id: "web", field: "place", 7.0)
    put([["id": "web", "name": "Site speed", "status": "paused", "next": "Rewritten by the scan"]], pj) // the scan rewrites the whole file
    let m = (get(mj) as! [String: [String: Any]])["web"]!
    precondition(m["note"] as? String == "Leave the fonts alone" && m["line"] as? String == "Fix the two slow scripts" && m["place"] == nil && m["evil"] == nil) // a bad place clears it
    patchMine(mj, id: "web", field: "note", ""); patchMine(mj, id: "web", field: "line", "")
    precondition((get(mj) as! [String: Any])["web"] == nil) // cleared fields leave nothing behind
    try? FileManager.default.removeItem(atPath: dir)
    print("mine ok"); exit(0)
}

// Self-check: Checkin --test-todos
if CommandLine.arguments.contains("--test-todos") {
    let a = cleanTodo(["t": "Ship it", "done": false, "due": "2026-10-30", "planned": "2026-10-28", "stage": "publish", "src": "cal-2026-10-28-540", "link": "claude://claude.ai/epitaxy/local_1", "junk": 1])!
    precondition(a.count == 7 && a["junk"] == nil && a["stage"] as? String == "publish" && a["planned"] as? String == "2026-10-28")
    let b = cleanTodo(["t": "x", "done": true, "due": "soon", "stage": "boss", "link": "https://evil", "dropped": "2026-10-28"])!
    precondition(b["due"] == nil && b["stage"] == nil && b["link"] == nil && b["dropped"] as? String == "2026-10-28")
    precondition(cleanTodo(["done": true]) == nil)
    // The race: the page read the list, the scan then added a to-do, then she ticks. The tick changes one to-do on the fresh list.
    let seen: [[String: Any]] = [["t": "Write intro", "done": false, "planned": "2026-10-28"], ["t": "Old", "done": true]]
    let onDisk = seen + [["t": "Added by the scan", "done": false, "stage": "admin"]]
    let r = applyTodo(onDisk, ["t": "Write intro", "was": false, "set": ["done": true]])
    precondition(r.list.count == 3 && r.list[2]["t"] as? String == "Added by the scan" && r.list[0]["done"] as? Bool == true && r.won == "Write intro")
    let dup = applyTodo([["t": "Weekly ask", "done": true], ["t": "Weekly ask", "done": false, "planned": "2026-10-28"]], ["t": "Weekly ask", "was": false, "set": ["done": true]])
    precondition(dup.list[0]["done"] as? Bool == true && dup.list[1]["done"] as? Bool == true) // the open copy is ticked, not last week's
    let drop = applyTodo(onDisk, ["t": "Write intro", "was": false, "set": ["done": true, "dropped": "2026-10-28"]])
    precondition(drop.won == nil && drop.list[0]["dropped"] as? String == "2026-10-28")
    let later = applyTodo(onDisk, ["t": "Write intro", "set": ["planned": "2026-10-29"]])
    precondition(later.list[0]["planned"] as? String == "2026-10-29" && later.list.count == 3)
    let stale = applyTodo([["t": "X", "done": true]], ["t": "X", "was": false, "set": ["done": true, "dropped": "2026-10-28"]])
    precondition(stale.list[0]["dropped"] == nil) // done elsewhere since she saw it: left alone
    let rows = applyTodo([["t": "W", "done": true, "planned": "2026-10-21"], ["t": "W", "done": true, "planned": "2026-10-28"]], ["t": "W", "j": 1, "was": true, "set": ["done": false]])
    precondition(rows.list[0]["done"] as? Bool == true && rows.list[1]["done"] as? Bool == false) // the row she tapped
    precondition(applyTodo(onDisk, ["reset": true]).list.allSatisfy { $0["done"] as? Bool == false })
    let dp = NSTemporaryDirectory() + "checkin-day-\(getpid()).json"
    try! JSONSerialization.data(withJSONObject: ["mission": "A", "plan": [["t": "A", "s": 480], ["t": "B", "s": 540], ["t": "B", "s": 600, "meet": true]]]).write(to: URL(fileURLWithPath: dp))
    editDay(dp, "A", "A2", gone: false); editDay(dp, "B", nil, gone: true)
    let dd = try! JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: dp))) as! [String: Any], pl = dd["plan"] as! [[String: Any]]
    precondition(dd["mission"] as? String == "A2" && pl.count == 2 && pl[0]["t"] as? String == "A2" && pl[1]["meet"] as? Bool == true) // renamed, moved one gone, the meeting stays
    let long = String(repeating: "word ", count: 40), ed = applyTodo([["t": "Old words", "done": false, "why": "settled 26 Oct"]], ["t": "Old words", "set": ["t": long]])
    precondition(ed.list[0]["t"] as? String == long && ed.list[0]["why"] as? String == "settled 26 Oct" && ed.list[0]["src"] as? String == "anne" && ed.list[0]["was_t"] as? String == "Old words") // edited in full, notes kept
    let bp = applyTodo([["t": "Pick", "done": false, "src": "bosun-pick"], ["t": "Block", "done": false, "src": "cal-2026-11-02-690"]], ["t": "Pick", "set": ["planned": "2026-11-03", "src": "anne"]]).list
    let cb = applyTodo(bp, ["t": "Block", "set": ["planned": "2026-11-03", "src": "anne"]]).list
    precondition(bp[0]["src"] as? String == "anne" && cb[1]["src"] as? String == "cal-2026-11-02-690") // her edit makes Bosun's pick hers; a calendar block keeps its own id
    // The race, on a real file: the page has read the list, the scan appends a to-do, then the tick arrives.
    let dir = NSTemporaryDirectory() + "checkin-test-\(getpid())", file = dir + "/projects.json", w = dir + "/wins.jsonl"
    try? FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
    let write = { (o: Any) in try! JSONSerialization.data(withJSONObject: o).write(to: URL(fileURLWithPath: file)) }
    write([["id": "p", "name": "P", "todos": seen]])
    write([["id": "p", "name": "P", "todos": onDisk]]) // the scan's write lands after the page read
    patchFile(file, wins: w, id: "p", ["todo": ["t": "Write intro", "j": 0, "was": false, "set": ["done": true]]])
    let back = (try! JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: file))) as! [[String: Any]])[0]["todos"] as! [[String: Any]]
    precondition(back.count == 3 && back[2]["t"] as? String == "Added by the scan" && back[0]["done"] as? Bool == true)
    precondition((try? String(contentsOfFile: w, encoding: .utf8))?.contains("Write intro") == true)
    try? FileManager.default.removeItem(atPath: dir)
    // Waiting items: still waiting dates it; arrived turns `then` into tomorrow's to-do and the next step; drop removes it.
    let proj: [String: Any] = ["id": "c", "todos": [["t": "Old", "done": false]], "waiting_on": [["who": "Acme", "what": "approval", "since": "2026-10-20", "then": "Work in Acme' edits"], ["who": "Scan", "what": "added later", "since": "2026-10-28"]]]
    let still = applyWait(proj, ["who": "Acme", "what": "approval", "act": "checked", "today": "2026-10-28"])
    precondition(((still["waiting_on"] as! [[String: Any]])[0]["checked"] as? String) == "2026-10-28" && (still["waiting_on"] as! [[String: Any]]).count == 2)
    let came = applyWait(proj, ["who": "Acme", "what": "approval", "act": "arrived", "plan": "2026-10-29"])
    let cw = came["waiting_on"] as! [[String: Any]], ct = came["todos"] as! [[String: Any]]
    precondition(cw.count == 1 && cw[0]["who"] as? String == "Scan" && ct.count == 2 && ct[1]["t"] as? String == "Work in Acme' edits" && ct[1]["planned"] as? String == "2026-10-29" && came["next"] as? String == "Work in Acme' edits" && ct[1]["added"] != nil)
    let dropped = applyWait(proj, ["who": "Acme", "what": "approval", "act": "drop", "today": "2026-10-28"])["waiting_on"] as! [[String: Any]]
    precondition(dropped.count == 2 && dropped[0]["dropped"] as? String == "2026-10-28") // kept, dated
    let lastDrop = applyWait(["waiting_on": [["who": "E", "what": "a"]], "state": "Waiting for E's sign-off"], ["who": "E", "what": "a", "act": "drop"])
    precondition(!(lastDrop["state"] as! String).lowercased().hasPrefix("waiting")) // the briefing stops calling it waiting
    let keepState = applyWait(["waiting_on": [["who": "E", "what": "a"]], "state": "Draft 2 is with the designer"], ["who": "E", "what": "a", "act": "arrived", "then": "Do b"])
    precondition(keepState["state"] as? String == "Draft 2 is with the designer") // a state that never said waiting is hers: left alone
    let reworded = applyWait(proj, ["who": "Acme", "what": "the approval of the case study", "act": "checked", "today": "2026-10-28"])
    precondition(((reworded["waiting_on"] as! [[String: Any]])[0]["checked"] as? String) == "2026-10-28") // scan reworded what: the only entry for that who
    let alone = applyWait(["waiting_on": [["who": "E", "what": "a"]], "state": "Waiting for E"], ["who": "E", "what": "a", "act": "arrived", "then": "Do b"])
    precondition(!(alone["state"] as! String).lowercased().contains("wait") && alone["next"] as? String == "Do b")
    precondition((applyWait(proj, ["who": "Gone", "what": "x", "act": "drop"])["waiting_on"] as! [[String: Any]]).allSatisfy { $0["dropped"] == nil }) // not there: no change
    precondition(cleanTodo(["t": "a", "done": false, "checked": "2026-10-28", "stage": "waiting"])?["checked"] as? String == "2026-10-28")
    let add = applyTodo(onDisk, ["add": ["t": "New one", "done": false]])
    precondition(add.list.count == 4 && applyTodo(add.list, ["add": ["t": "New one", "done": false]]).list.count == 4)
    // "What's next?" at the evening close: her step becomes the next and an agreed to-do, in one write on the fresh file.
    let nd = NSTemporaryDirectory() + "checkin-next-\(getpid())", nf = nd + "/projects.json"
    try? FileManager.default.createDirectory(atPath: nd, withIntermediateDirectories: true)
    try! JSONSerialization.data(withJSONObject: [["id": "q", "next": "Old", "todos": [["t": "Scan's", "done": false, "stage": "admin"]], "suggestions": ["An idea"]], ["id": "other", "next": "Keep"]]).write(to: URL(fileURLWithPath: nf))
    patchFile(nf, wins: nd + "/wins.jsonl", id: "q", ["next": "Write the brief", "todo": ["add": ["t": "Write the brief", "done": false, "src": "anne"]]])
    patchFile(nf, wins: nd + "/wins.jsonl", id: "q", ["next": "Write the brief", "todo": ["add": ["t": "Write the brief", "done": false, "src": "anne"]]]) // a second save adds nothing
    let nl = try! JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: nf))) as! [[String: Any]], nq = nl[0], nt = nq["todos"] as! [[String: Any]]
    precondition(nq["next"] as? String == "Write the brief" && nq["last_touched"] as? String == today() && nt.count == 2 && nt[0]["stage"] as? String == "admin")
    precondition(nt[1]["src"] as? String == "anne" && nt[1]["added"] as? String == today() && nt[1]["done"] as? Bool == false && nt[1]["planned"] == nil)
    precondition((nq["suggestions"] as? [String]) == ["An idea"] && nl[1]["next"] as? String == "Keep" && !FileManager.default.fileExists(atPath: nd + "/wins.jsonl"))
    patchFile(nf, wins: nd + "/wins.jsonl", id: "q", ["status": "done"]) // "it's done" on the card: closed today, nothing else touched
    let dq = (try! JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: nf))) as! [[String: Any]])[0]
    precondition(dq["status"] as? String == "done" && dq["closed"] as? String == today() && dq["next"] as? String == "Write the brief" && (dq["todos"] as! [[String: Any]]).count == 2)
    try! JSONSerialization.data(withJSONObject: ["date": today(), "plan": [["t": "A"]]]).write(to: URL(fileURLWithPath: nd + "/day.json"))
    markClosed(nd + "/day.json") // the close is saved without losing the morning plan
    let dc = try! JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: nd + "/day.json"))) as! [String: Any]
    precondition(dc["eveClosed"] is String && (dc["plan"] as? [[String: Any]])?.count == 1)
    markClosed(nd + "/none/day.json"); precondition(FileManager.default.fileExists(atPath: nd + "/none/day.json")) // no briefing today: still saved
    try? FileManager.default.removeItem(atPath: nd)
    print("ok"); exit(0)
}

let app = App()
// One widget only: a second copy (the login agent plus a manual open) quits straight away.
// exit(0) is a clean exit, so the login agent's KeepAlive doesn't bring the duplicate back.
if NSRunningApplication.runningApplications(withBundleIdentifier: "local.checkin.widget").contains(where: { $0.processIdentifier != getpid() }) { exit(0) }
NSApplication.shared.delegate = app
NSApplication.shared.setActivationPolicy(.accessory)
NSApplication.shared.run()
