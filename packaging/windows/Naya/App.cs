using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using Microsoft.Win32;

class App : Form {
    public Settings Settings = Settings.Read();
    public readonly List<Project> Projects = new List<Project>();
    public readonly List<Form> Pictures = new List<Form>();
    public Action<Project, State.Card> Notify;
    public Colours Colours = Colours.WindowsIsDark ? Colours.Night : Colours.Light;
    public WebView2 Web;
    public readonly ListBox List = new ListBox();
    public readonly FlowLayoutPanel Strip = new FlowLayoutPanel();
    public readonly Label Note = new Label();
    public readonly NotifyIcon Tray = new NotifyIcon();
    public bool SeesPage;
    readonly SplitContainer split = new SplitContainer();
    readonly Panel foot = new Panel(), under = new Panel();
    readonly Button opener = new RoundButton { Name = "open" }, less = new RoundButton { Name = "remove", Text = "\u2212" };
    public readonly float Dense;
    readonly Font big;
    readonly ToolTip tip = new ToolTip();
    readonly EventWaitHandle front;
    CoreWebView2Environment env;
    IDictionary<string, string> given;
    string naya, oops = "", drawn = "", signed = "", menued = "";
    bool filling;
    volatile bool leaving;
    #if !TESTING
    bool told;
    #endif
    Project last;

    static string Say(string ko, string en) { return Words.Say(ko, en); }
    public int Px(int x) { return (int)Math.Round(x * Dense); }
    public Project Chosen { get { return List.SelectedIndex >= 0 && List.SelectedIndex < Projects.Count ? Projects[List.SelectedIndex] : null; } }
    public int Servers { get { return Projects.Sum(p => p.Servers); } }

    public App(EventWaitHandle front) {
        this.front = front;
        using (var g = Graphics.FromHwnd(IntPtr.Zero)) Dense = g.DpiX / 96;  // of the screen: asking the window would make it now, before it knows its place
        Font = new Font("Segoe UI", 9.75f); big = new Font("Segoe UI", 13);
        Text = "Naya"; Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(Px(1080), Px(720)); MinimumSize = SizeFromClientSize(new Size(Px(640), Px(420)));
        var room = Screen.PrimaryScreen.WorkingArea;
        Size = new Size(Math.Min(Width, room.Width), Math.Min(Height, room.Height));
        Build();
        Notify = Balloon;
        Tray.DoubleClick += (s, e) => Front();
        Tray.BalloonTipClicked += (s, e) => { Choose(last); Front(); };
        SystemEvents.UserPreferenceChanged += (s, e) => { if (IsHandleCreated) BeginInvoke(new Action(() => Dress(Colours.WindowsIsDark ? Colours.Night : Colours.Light))); };
    }

    protected override void OnLoad(EventArgs e) {
        base.OnLoad(e);
        foreach (var f in Settings.projects) Projects.Add(Made(f));
        Fill(0);
        given = Given();
        naya = Settings.naya != "" ? Settings.naya : Find.Naya(given);
        Dress(Colours);
        Tray.Visible = true;
        if (naya != "") foreach (var p in Projects.ToList()) p.Open(naya, given);
        Draw();
        MakeWeb();
        var wait = new Thread(() => { while (!leaving) if (front.WaitOne(100) && !leaving) BeginInvoke(new Action(Front)); }) { IsBackground = true };  // a second start asks for the window
        wait.Start();
        #if TESTING
        Driver.Begin(this);
        #endif
    }

    IDictionary<string, string> Given() {
        var all = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (DictionaryEntry e in Environment.GetEnvironmentVariables()) all[(string)e.Key] = (string)e.Value;
        foreach (var e in Settings.env) all[e.Key] = e.Value;
        all.Remove("LC_ALL"); all.Remove("LC_MESSAGES");
        all["LANG"] = Say("ko_KR.UTF-8", "en_US.UTF-8"); all["PYTHONUTF8"] = "1";
        return all;
    }

    // the projects
    Project Made(string folder) {
        var p = new Project(folder);
        p.Changed = (q, fresh) => {
            foreach (var c in fresh) Notify(q, c);
            Draw();
        };
        return p;
    }

    public bool Add(string folder) {
        oops = "";
        if (!File.Exists(Path.Combine(folder, "naya.toml"))) {
            oops = Say("그 폴더에는 naya.toml이 없습니다. Naya 프로젝트의 폴더를 여세요", "That folder has no naya.toml. Open the folder of a Naya project");
            Draw();
            return false;
        }
        var row = Projects.FindIndex(p => string.Equals(p.Folder, folder, StringComparison.OrdinalIgnoreCase));
        if (row < 0) {
            Projects.Add(Made(folder));
            row = Projects.Count - 1;
            Save();
            if (naya != "") Projects[row].Open(naya, given);
        }
        Fill(row);
        Draw();
        return true;
    }

    void Save() {
        Settings.projects = Projects.Select(p => p.Folder).ToList();
        try { Settings.Write(); } catch (Exception e) { oops = e.Message; }
    }

    void Open() {
        using (var o = new OpenFileDialog { Title = Say("프로젝트의 naya.toml을 고르세요", "Choose the naya.toml of a project"), Filter = "naya.toml|naya.toml", FileName = "naya.toml", CheckFileExists = true })
            if (o.ShowDialog(this) == DialogResult.OK) Add(Path.GetDirectoryName(o.FileName));
    }

    void Remove() {
        var p = Chosen;
        if (p == null || p.Servers > 0 && !Sure(p.Servers)) return;
        var row = List.SelectedIndex;
        p.Close();
        Projects.RemoveAt(row);
        Fill(Math.Min(row, Projects.Count - 1));
        Save(); Draw();
    }

    void Fill(int row) {
        filling = true;
        List.Items.Clear();
        foreach (var p in Projects) List.Items.Add(Spoken(p));
        List.SelectedIndex = row < Projects.Count ? row : -1;
        filling = false;
    }

    static string Spoken(Project p) { return p.Name + ", " + Tone.Of(p.Tone).Words; }  // the shape beside the name, for who does not see it

    void Choose(Project p) { if (Projects.Contains(p)) List.SelectedIndex = Projects.IndexOf(p); }

    // how it looks
    void Build() {
        split.Dock = DockStyle.Fill; split.FixedPanel = FixedPanel.Panel1; split.SplitterWidth = 1; split.TabStop = false;
        split.Size = ClientSize; split.Panel1MinSize = Px(170); split.SplitterDistance = Px(210);
        Controls.Add(split);
        List.Dock = DockStyle.Fill; List.BorderStyle = BorderStyle.None; List.DrawMode = DrawMode.OwnerDrawFixed; List.ItemHeight = Px(38); List.IntegralHeight = false;
        List.AccessibleName = Say("내 프로젝트", "My projects");
        List.DrawItem += DrawItem;
        List.SelectedIndexChanged += (s, e) => { if (!filling) { oops = ""; Draw(); } List.Invalidate(); };
        opener.Text = "+  " + Say("프로젝트 열기", "Open a project"); opener.Click += (s, e) => Open(); opener.TextAlign = ContentAlignment.MiddleLeft;
        less.Click += (s, e) => Remove(); less.AccessibleName = Say("목록에서 빼기", "Take it out of the list"); tip.SetToolTip(less, Say("목록에서 빼기. 폴더는 그대로 있습니다", "Take it out of the list. The folder stays"));
        under.Dock = DockStyle.Bottom; under.Height = Px(52);
        opener.SetBounds(Px(8), Px(8), split.Panel1.Width - Px(52), Px(36)); opener.Anchor = AnchorStyles.Left | AnchorStyles.Right | AnchorStyles.Top;
        less.SetBounds(split.Panel1.Width - Px(42), Px(8), Px(34), Px(36)); less.Anchor = AnchorStyles.Right | AnchorStyles.Top;
        under.Width = split.Panel1.Width;
        under.Controls.Add(opener); under.Controls.Add(less);
        split.Panel1.Padding = new Padding(0, Px(8), 0, 0);
        split.Panel1.Controls.Add(List); split.Panel1.Controls.Add(under);
        foot.Dock = DockStyle.Bottom; foot.Height = Px(84); foot.Visible = false;
        foot.Paint += (s, e) => { using (var pen = new Pen(Colours.Line)) e.Graphics.DrawLine(pen, 0, 0, foot.Width, 0); };
        foot.Resize += (s, e) => foot.Invalidate();
        Strip.Dock = DockStyle.Fill; Strip.WrapContents = false; Strip.AutoScroll = true; Strip.Padding = new Padding(Px(14), Px(12), Px(4), 0);
        foot.Padding = new Padding(0, 1, 0, 0);
        foot.Controls.Add(Strip);
        Note.Dock = DockStyle.Fill; Note.TextAlign = ContentAlignment.MiddleCenter; Note.Font = big; Note.UseMnemonic = false; Note.Padding = new Padding(Px(40));
        split.Panel2.Controls.Add(Note); split.Panel2.Controls.Add(foot);
    }

    public void Dress(Colours c) {
        Colours = c;
        BackColor = Note.BackColor = foot.BackColor = Strip.BackColor = split.Panel2.BackColor = c.Ground;
        split.BackColor = c.Line;
        split.Panel1.BackColor = List.BackColor = under.BackColor = c.Soft;
        List.ForeColor = Note.ForeColor = c.Ink;
        foreach (var b in new[] { opener, less }) { Look.Dress(b, c, false); b.BackColor = c.Soft; b.FlatAppearance.BorderSize = 0; b.FlatAppearance.MouseOverBackColor = c.Line; }
        foreach (var f in Pictures.Concat(new Form[] { this })) Look.Frame(f, c.Dark);
        if (Web != null) Web.DefaultBackgroundColor = c.Ground;  // the page follows Windows by itself
        drawn = "";
        List.Invalidate(); foot.Invalidate();
        Draw();
    }

    /// Where the shape and the name of a row stand, and whether the name has room.
    public Rectangle[] Parts(Rectangle row, string name, out bool cut) {
        var sign = new Rectangle(row.X + Px(14), row.Y + (row.Height - Px(16)) / 2, Px(16), Px(16));
        var text = new Rectangle(sign.Right + Px(9), row.Y, row.Right - sign.Right - Px(17), row.Height);
        cut = TextRenderer.MeasureText(name, List.Font, Size.Empty, TextFormatFlags.NoPadding | TextFormatFlags.NoPrefix).Width > text.Width;
        return new[] { sign, text };
    }

    void DrawItem(object sender, DrawItemEventArgs e) {
        if (e.Index < 0 || e.Index >= Projects.Count) return;
        var p = Projects[e.Index];
        bool cut, on = (e.State & DrawItemState.Selected) != 0;
        using (var b = new SolidBrush(Colours.Soft)) e.Graphics.FillRectangle(b, e.Bounds);
        if (on) {
            var r = Rectangle.Inflate(e.Bounds, -Px(6), -Px(2));
            e.Graphics.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            using (var path = Look.Rounded(r, Px(7))) using (var b = new SolidBrush(Colours.Card)) using (var pen = new Pen(Colours.Line)) { e.Graphics.FillPath(b, path); e.Graphics.DrawPath(pen, path); }
        }
        var parts = Parts(e.Bounds, p.Name, out cut);
        Tone.Of(p.Tone).Draw(e.Graphics, parts[0], Colours);
        TextRenderer.DrawText(e.Graphics, p.Name, List.Font, parts[1], Colours.Ink, TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix | TextFormatFlags.NoPadding);
        if (List.Focused && (e.State & DrawItemState.NoFocusRect) == 0) ControlPaint.DrawFocusRectangle(e.Graphics, Rectangle.Inflate(e.Bounds, -Px(3), 0), Colours.Ink, Colours.Soft);
    }

    /// What the window has to say instead of a page.
    string Instead {
        get {
            if (oops != "") return oops;
            if (naya == "") return Say("Naya가 없습니다. 터미널에서 이렇게 설치하세요\npip install naya-lang", "There is no Naya. Install it in a terminal\npip install naya-lang");
            return Chosen == null ? Say("Naya 프로젝트를 여세요", "Open a folder with a Naya project") : Chosen.Note;
        }
    }

    void Draw() {
        if (leaving || naya == null) return;
        var p = Chosen;
        var words = Instead;
        for (var i = 0; i < Projects.Count && i < List.Items.Count; i++) {
            var now = Spoken(Projects[i]);
            if ((string)List.Items[i] == now) continue;
            filling = true; List.Items[i] = now; filling = false;
        }
        Text = p == null ? "Naya" : p.Name;
        if (Note.Text != words) Note.Text = words;
        SeesPage = words == "" && p != null && p.Page != null && Web != null && Web.CoreWebView2 != null;
        if (Web != null) {
            if (SeesPage && (Web.Source == null || Web.Source.Port != p.Page.Port)) Web.CoreWebView2.Navigate(p.Page.AbsoluteUri);
            Web.Visible = SeesPage;
        }
        Programs(words == "" ? p : null);
        Signs();
    }

    void Programs(Project p) {
        var tiles = p == null || p.State == null ? new List<State.Tile>() : p.State.tiles.Where(t => p.Button(t) != null).ToList();
        foot.Visible = tiles.Count > 0;
        var now = string.Join("\n", tiles.Select(t => {
            var r = p.RunOf(t.name) ?? new Run();
            return string.Join("|", p.Folder, t.name, p.Button(t).Title, t.live, r.Say, r.Failed, r.Held != null);
        }));
        if (now == drawn) return;  // a button must not be exchanged under the mouse
        drawn = now;
        var focus = Strip.Controls.OfType<Place>().Where(x => x.Go.Focused).Select(x => x.Go.Name).FirstOrDefault();
        var scrolled = Strip.AutoScrollPosition;
        Strip.SuspendLayout();
        var old = Strip.Controls.Cast<Control>().ToList();
        Strip.Controls.Clear();
        foreach (var o in old) o.Dispose();
        foreach (var t in tiles) {
            var it = t; var b = p.Button(t); var r = p.RunOf(t.name) ?? new Run();
            var place = new Place(t.name, t.kind == "server" && t.live ? Say("답하는 중", "answering") : r.Say, r.Failed, b, t.kind == "server" && !t.live && b.May && r.Held == null, Colours, Font, Px);
            place.Go.Click += (s, e) => p.Push(p.State.tiles.FirstOrDefault(x => x.name == it.name) ?? it);
            if (r.Failed || r.Held != null) tip.SetToolTip(place.Said, place.Said.Text);
            Strip.Controls.Add(place);
            if (t.name == focus) place.Go.Select();
        }
        Strip.ResumeLayout();
        Strip.AutoScrollPosition = new Point(-scrolled.X, 0);
    }

    // the notification area
    void Signs() {
        var worst = Tone.Worst(Projects.Select(p => p.Tone));
        if (signed != worst.Name) {
            signed = worst.Name;
            var was = Tray.Icon;
            Tray.Icon = worst.Sign(SystemInformation.SmallIconSize.Width);
            Tray.Text = worst.Name == "quiet" ? "Naya" : "Naya: " + worst.Words;
            if (was != null) was.Dispose();
        }
        var now = string.Join("\n", Projects.Select(p => p.Folder + "|" + Spoken(p)));
        if (menued == now && Tray.ContextMenuStrip != null) return;
        menued = now;
        var m = new ContextMenuStrip();
        foreach (var p in Projects) {
            var q = p;
            var picture = new Bitmap(Px(16), Px(16));
            using (var g = Graphics.FromImage(picture)) Tone.Of(p.Tone).Draw(g, new RectangleF(0, 0, picture.Width, picture.Height), Colours.Light);
            m.Items.Add(new ToolStripMenuItem(p.Name.Replace("&", "&&"), picture, (s, e) => { Choose(q); Front(); }) { AccessibleName = Spoken(p) });
        }
        if (Projects.Count > 0) m.Items.Add(new ToolStripSeparator());
        m.Items.Add(Say("창 열기", "Open the window"), null, (s, e) => Front());
        m.Items.Add(Say("Naya 끝내기", "Quit Naya"), null, (s, e) => Quit());
        var before = Tray.ContextMenuStrip;
        Tray.ContextMenuStrip = m;
        if (before != null && !before.Visible) before.Dispose();
    }

    void Balloon(Project p, State.Card c) {
        last = p;
        Tray.ShowBalloonTip(10000, p.Name + " · " + c.name, c.say == "" ? c.name : c.say, c.kind == "need" ? ToolTipIcon.Warning : ToolTipIcon.Info);
    }

    public void Front() {
        Show();
        if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
        Activate();
    }

    // the pages. They get nothing from the app, for what an AI has written may be on them; a server is started by the buttons only
    async void MakeWeb() {
        var w = new WebView2 { Dock = DockStyle.Fill, Visible = false, DefaultBackgroundColor = Colours.Ground, AllowExternalDrop = false };
        split.Panel2.Controls.Add(w);
        w.BringToFront();
        try {
            if (env == null) env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(Settings.Folder, "web"), new CoreWebView2EnvironmentOptions(OnlyHere));
            await Ready(w);
        } catch (Exception e) {
            if (leaving) return;
            oops = e is WebView2RuntimeNotFoundException
                ? Say("창에 그림을 그리는 Windows의 부품이 없습니다. Microsoft의 WebView2 Runtime을 설치하세요", "Windows has no part here that draws the pictures. Install the WebView2 Runtime of Microsoft")
                : Say("그림을 그릴 수 없습니다: ", "The pictures cannot be drawn: ") + e.Message;
            Draw();
            return;
        }
        Web = w;
        w.CoreWebView2.ProcessFailed += (s, e) => BeginInvoke(new Action(() => {
            if (leaving || Web != w) return;
            if (e.ProcessFailedKind != CoreWebView2ProcessFailedKind.BrowserProcessExited) { if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited) w.Reload(); return; }
            Web = null; env = null;
            split.Panel2.Controls.Remove(w); w.Dispose();
            MakeWeb();
        }));
        Draw();
    }

    async Task Ready(WebView2 w) {
        var o = env.CreateCoreWebView2ControllerOptions();
        o.IsInPrivateModeEnabled = true;
        await w.EnsureCoreWebView2Async(env, o);
        var c = w.CoreWebView2;
        c.Settings.AreHostObjectsAllowed = c.Settings.IsWebMessageEnabled = c.Settings.AreDevToolsEnabled = c.Settings.IsStatusBarEnabled = false;
        c.Settings.IsPasswordAutosaveEnabled = c.Settings.IsGeneralAutofillEnabled = c.Settings.AreDefaultScriptDialogsEnabled = false;
        c.NavigationStarting += (s, e) => e.Cancel = !Here(e.Uri);
        c.FrameNavigationStarting += (s, e) => e.Cancel = !Here(e.Uri);
        c.LaunchingExternalUriScheme += (s, e) => e.Cancel = true;
        c.DownloadStarting += (s, e) => e.Cancel = true;
        c.PermissionRequested += (s, e) => e.State = CoreWebView2PermissionState.Deny;
        c.NewWindowRequested += NewWindow;
    }

    // WebView2 asks whether it may go to an address while it is already asking there. So it finds no other computer at all, whatever is on a page
    const string OnlyHere = "--no-proxy-server --host-resolver-rules=\"MAP * ~NOTFOUND , EXCLUDE 127.0.0.1\"";

    static bool Here(string address) {
        Uri u;
        return Uri.TryCreate(address, UriKind.Absolute, out u) && u.Scheme == "http" && u.Host == "127.0.0.1";
    }

    async void NewWindow(object sender, CoreWebView2NewWindowRequestedEventArgs e) {
        e.Handled = true;
        if (!Here(e.Uri)) return;
        var later = e.GetDeferral();
        try {
            var w = new WebView2 { Dock = DockStyle.Fill, DefaultBackgroundColor = Colours.Ground, AllowExternalDrop = false };
            var f = new Form { Text = "Naya", Icon = Icon, ClientSize = new Size(Px(1100), Px(760)), StartPosition = FormStartPosition.CenterScreen, BackColor = Colours.Ground };
            f.Controls.Add(w);
            Look.Frame(f, Colours.Dark);
            f.FormClosed += (s, x) => { Pictures.Remove(f); f.Dispose(); };
            f.Show();
            await Ready(w);
            w.CoreWebView2.DocumentTitleChanged += (s, x) => { if (w.CoreWebView2.DocumentTitle != "") f.Text = w.CoreWebView2.DocumentTitle; };
            e.NewWindow = w.CoreWebView2;
            Pictures.Add(f);
        } catch (Exception) { }  // it was closed before it was ready
        finally { later.Complete(); }
    }

    // the end
    public string Question(int n) {
        return n == 0 ? "" : Say("여기서 켠 서버 " + n + "개가 함께 꺼집니다", n == 1 ? "1 server that was started here ends too" : n + " servers that were started here end too");
    }

    bool Sure(int n) {
        #if TESTING
        return true;
        #else
        return MessageBox.Show(this, Question(n), "Naya", MessageBoxButtons.OKCancel, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) == DialogResult.OK;
        #endif
    }

    public void Quit() {
        if (leaving || Servers > 0 && !Sure(Servers)) return;
        Hide();
        EndAll();
        Application.Exit();
    }

    /// The servers give the answers that they are making; who takes longer than Windows waits is ended with the job (Runner.cs).
    void EndAll() {
        if (leaving) return;
        leaving = true;
        Tray.Visible = false;
        var all = Projects.SelectMany(p => p.All).ToList();
        foreach (var p in Projects) p.Close();
        for (var end = Stopwatch.StartNew(); end.Elapsed.TotalSeconds < 4 && all.Any(h => !h.Over); Thread.Sleep(20)) Application.DoEvents();
    }

    protected override void OnFormClosing(FormClosingEventArgs e) {
        if (!leaving && e.CloseReason == CloseReason.UserClosing) {  // the sign beside the clock goes on
            e.Cancel = true;
            Hide();
            #if !TESTING
            if (!told) { told = true; last = Chosen; Tray.ShowBalloonTip(5000, "Naya", Say("여기서 계속 지켜봅니다. 끝내려면 이 표시를 오른쪽 단추로 누르세요", "It goes on watching here. To end it, press this sign with the right button"), ToolTipIcon.None); }
            #endif
        } else EndAll();
        base.OnFormClosing(e);
    }

    protected override bool ProcessCmdKey(ref Message m, Keys k) {
        if (k == (Keys.Control | Keys.O)) { Open(); return true; }
        if (k == (Keys.Control | Keys.W)) { Close(); return true; }
        if (k == (Keys.Control | Keys.Q)) { Quit(); return true; }
        return base.ProcessCmdKey(ref m, k);
    }

    #if TESTING
    protected override bool ShowWithoutActivation { get { return true; } }

    protected override void WndProc(ref Message m) {
        base.WndProc(ref m);
        if (m.Msg == 0x24) { System.Runtime.InteropServices.Marshal.WriteInt32(m.LParam, 32, 4000); System.Runtime.InteropServices.Marshal.WriteInt32(m.LParam, 36, 4000); }  // wider than the screen of a computer for tests
    }
    #endif
}
