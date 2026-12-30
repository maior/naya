using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

/// All that this app starts, and what that starts, is in one job of Windows: when the app is gone, however it went, Windows ends the rest.
static class Together {
    [StructLayout(LayoutKind.Sequential)]
    struct Limits {
        public long PerProcess, PerJob; public uint Flags; public UIntPtr Least, Most; public uint Active; public UIntPtr Affinity; public uint Priority, Scheduling;
        public ulong Reads, Writes, Others, ReadBytes, WrittenBytes, OtherBytes; public UIntPtr ProcessMemory, JobMemory, PeakProcess, PeakJob;
    }
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr CreateJobObject(IntPtr security, string name);
    [DllImport("kernel32.dll")] static extern bool SetInformationJobObject(IntPtr job, int what, ref Limits limits, int size);
    [DllImport("kernel32.dll")] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
    static IntPtr job;  // Windows closes it with the app, and that ends them

    public static void Begin() {
        job = CreateJobObject(IntPtr.Zero, null);
        var limits = new Limits { Flags = 0x2000 };  // KILL_ON_JOB_CLOSE
        if (SetInformationJobObject(job, 9, ref limits, Marshal.SizeOf(limits))) AssignProcessToJobObject(job, GetCurrentProcess());
    }
}

/// A `naya ..` that this app has started. Its stdin is held open: when it closes naya ends as with Ctrl+C (--held).
class Held {
    readonly Process p;
    public List<string> Said = new List<string>();
    public bool Over { get; private set; }

    Held(Process p) { this.p = p; }

    /// null when it cannot be started. heard and ended come on the thread of the window.
    public static Held Start(string naya, string args, string folder, IDictionary<string, string> env, Action<string> heard, Action<int> ended) {
        var i = new ProcessStartInfo(naya, args) {
            WorkingDirectory = folder, UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        i.EnvironmentVariables.Clear();
        foreach (var e in env) i.EnvironmentVariables[e.Key] = e.Value;
        var p = new Process { StartInfo = i };
        try { p.Start(); } catch (Exception) { return null; }
        var h = new Held(p);
        var window = SynchronizationContext.Current;
        Action<StreamReader> read = r => {
            string line;
            while ((line = r.ReadLine()) != null) {
                var said = line;
                window.Post(_ => {
                    h.Said.Add(said);
                    if (h.Said.Count > 50) h.Said.RemoveAt(0);
                    heard(said);
                }, null);
            }
        };
        var errors = new Thread(() => read(p.StandardError)) { IsBackground = true };
        errors.Start();
        new Thread(() => {
            read(p.StandardOutput);
            errors.Join();
            p.WaitForExit();
            var code = p.ExitCode;
            window.Post(_ => { h.Over = true; ended(code); }, null);
        }) { IsBackground = true }.Start();
        return h;
    }

    public void End() { try { p.StandardInput.Close(); } catch (Exception) { } }  // it may have gone before
}

/// A program of a project, as far as it was started from here.
class Run {
    public Held Held;
    public bool Live, Again, Failed;  // it was seen running; start it once more as soon as it has ended
    public string Say = "";
}

class Press {
    public string Title;
    public bool May;
    public Press(string title, bool may) { Title = title; May = may; }
}

/// A folder with a naya.toml: its `naya home`, what that says, and the programs that were started from here.
class Project {
    public readonly string Folder;
    public State State;
    public Uri Page;
    public string Note = "";
    public readonly Dictionary<string, Run> Runs = new Dictionary<string, Run>();
    public Action<Project, List<State.Card>> Changed = (p, c) => { };
    readonly SynchronizationContext window = SynchronizationContext.Current;
    static readonly List<State.Card> nothing = new List<State.Card>();
    Held home;
    bool over;
    int tries;
    string naya = "";
    IDictionary<string, string> env;
    volatile HttpWebRequest listening;

    public Project(string folder) { Folder = folder; }

    static string Say(string ko, string en) { return Words.Say(ko, en); }

    public string Name {
        get {
            var t = State == null ? "" : State.title;
            return t.Contains(" ") ? t.Substring(0, t.LastIndexOf(' ')) : Path.GetFileName(Folder.TrimEnd('\\', '/'));
        }
    }
    public string Tone { get { return Note != "" || State == null || State.head == null ? "quiet" : State.head.tone; } }
    public int Servers { get { return Runs.Count(r => r.Value.Held != null && State != null && State.tiles.Any(t => t.name == r.Key && t.kind == "server")); } }
    public IEnumerable<Held> All { get { return new[] { home }.Concat(Runs.Values.Select(r => r.Held)).Where(h => h != null); } }

    public void Open(string naya, IDictionary<string, string> env) {
        this.naya = naya; this.env = env;
        Begin();
    }

    void Begin() {
        if (over) return;
        if (!File.Exists(Path.Combine(Folder, "naya.toml"))) {
            Tell(Say(Folder + " 가 없거나 naya.toml이 없습니다", Folder + " is not there, or has no naya.toml"));
            return;
        }
        Held mine = null;
        mine = home = Held.Start(naya, "home --no-open --held", Folder, env, line => {
            var m = Regex.Match(line, @"http://127\.0\.0\.1:[0-9]+");
            if (Page != null || over || !m.Success) return;
            Page = new Uri(m.Value); Note = "";
            Listen();
            Changed(this, nothing);
        }, code => {
            if (over) return;
            var said = mine.Said.LastOrDefault() ?? "";
            home = null; Page = null;
            if (code == 2) { Tell(Say("Naya가 오래되었습니다. pip install -U naya-lang", "This Naya is too old. pip install -U naya-lang")); return; }
            if (++tries > 5) { Tell(said); return; }
            Changed(this, nothing);
            Later(1000, Begin);
        });
        if (home == null) { Tell(Say("Naya를 켤 수 없습니다: " + naya, "Naya cannot be started: " + naya)); return; }
        Later(3000, () => { if (home == mine && Page == null && Note == "") Tell(Say("Naya를 켜는 중입니다", "Naya is starting")); });
    }

    static void Later(int ms, Action what) {
        var t = new System.Windows.Forms.Timer { Interval = ms };
        t.Tick += (s, e) => { t.Dispose(); what(); };
        t.Start();
    }

    void Tell(string s) { Note = s; Changed(this, nothing); }

    public void Close() {
        over = true;
        foreach (var r in Runs.Values) r.Again = false;
        foreach (var h in All) h.End();
        var l = listening;
        if (l != null) l.Abort();
    }

    // what naya home says
    void Listen() {
        var page = Page;
        new Thread(() => {
            try {
                var q = (HttpWebRequest)WebRequest.Create(new Uri(page, "live"));
                q.Proxy = null;  // the proxy of a company does not know this computer
                q.Timeout = 20000; q.ReadWriteTimeout = 60000;  // it says something every 15 seconds
                listening = q;
                using (var r = new StreamReader(q.GetResponse().GetResponseStream(), Encoding.UTF8)) {
                    string line;
                    while ((line = r.ReadLine()) != null) {
                        if (!line.StartsWith("data: ")) continue;
                        State now;
                        try { now = Json.Read<State>(line.Substring(6)); } catch (Exception) { continue; }
                        if (now != null && now.tiles != null && now.cards != null) window.Post(_ => Hear(now), null);
                    }
                }
            } catch (Exception) { }  // it has ended, or this has: what follows decides
            window.Post(_ => Later(1000, () => { if (!over && Page == page) Listen(); }), null);
        }) { IsBackground = true }.Start();
    }

    void Hear(State now) {
        if (over) return;
        tries = 0;
        var fresh = State.News(State, now);
        State = now;
        foreach (var t in now.tiles) {
            Run r;
            if (Runs.TryGetValue(t.name, out r) && r.Held != null) r.Live = r.Live || t.live;
        }
        Changed(this, fresh);
    }

    // the buttons
    public Run RunOf(string name) {
        Run r;
        return Runs.TryGetValue(name, out r) ? r : null;
    }

    /// What the button of a program says; null for a library, which others run.
    public Press Button(State.Tile t) {
        var r = RunOf(t.name);
        var held = r != null && r.Held != null;
        if (t.kind == "library") return null;
        if (t.kind != "server") return held ? new Press(Say("멈추기", "Stop"), true) : new Press(Say("돌리기", "Run"), true);
        if (!held) return t.live ? new Press(Say("다른 곳에서 켬", "Started elsewhere"), false) : new Press(Say("켜기", "Start"), true);
        if (t.live) return new Press(Say("끄기", "Stop"), true);
        return r.Live ? new Press(Say("다시 켜기", "Start again"), true) : new Press(Say("취소", "Cancel"), true);
    }

    public void Push(State.Tile t) {
        var b = Button(t);
        if (b == null || !b.May) return;
        var r = RunOf(t.name) ?? new Run();
        Runs[t.name] = r;
        if (r.Held != null) {
            r.Again = t.kind == "server" && !t.live && r.Live;  // it has stopped, and only its picture is there
            r.Held.End();
        } else Start(t, r);
        Changed(this, nothing);
    }

    void Start(State.Tile t, Run r) {
        var server = t.kind == "server";
        r.Live = r.Again = r.Failed = false;
        r.Say = server ? Say("켜는 중", "starting") : Say("도는 중", "running");
        Held mine = null;
        mine = r.Held = Held.Start(naya, "run " + t.name + " --held", Folder, env, line => {
            if (line.StartsWith("ok: wrote ") || line.Trim() == "") return;
            r.Say = line;
            Changed(this, nothing);
        }, code => {
            r.Held = null;
            r.Failed = code != 0 && !r.Again;
            if (server && code == 0) r.Say = "";
            if (r.Failed) {
                var error = mine.Said.FirstOrDefault(s => s.Contains("error: "));  // the lines after it point at the place
                var stop = mine.Said.LastOrDefault(s => s.StartsWith("[!_!] "));  // the page says why
                r.Say = stop != null ? stop.Substring(6) : error ?? r.Say;
            }
            if (r.Again && !over) Start(t, r);
            Changed(this, nothing);
        });
        if (r.Held == null) { r.Say = Say("켤 수 없습니다", "it cannot be started"); r.Failed = true; }
    }
}
