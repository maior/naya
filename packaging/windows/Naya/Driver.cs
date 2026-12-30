#if TESTING
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

/// Only in the app of the tests (make.py --test): presses the real buttons, and says what is really on the window.
static class Driver {
    static readonly List<string> told = new List<string>();
    static readonly Stream answers = Console.OpenStandardOutput();

    public static void Begin(App a) {
        a.Notify = (p, c) => told.Add(p.Name + " " + c.name + ": " + c.say);
        new Thread(() => {
            var r = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));
            string line;
            while ((line = r.ReadLine()) != null) {
                var q = Json.Read<Dictionary<string, object>>(line);
                a.BeginInvoke(new Action(async () => {
                    try { await Answer(a, q); } catch (Exception e) { Reply(new { ok = false, error = e.ToString() }); }
                }));
            }
        }) { IsBackground = true }.Start();
    }

    static void Reply(object x) {
        var d = Encoding.UTF8.GetBytes(Json.Write(x) + "\n");
        answers.Write(d, 0, d.Length); answers.Flush();
    }

    static IEnumerable<Control> All(Control c) { return new[] { c }.Concat(c.Controls.Cast<Control>().SelectMany(All)); }

    static async Task Answer(App a, Dictionary<string, object> q) {
        switch ((string)q["do"]) {
            case "press":
                var b = All(a).OfType<Button>().FirstOrDefault(x => x.Name == (string)q["id"]);
                var may = b != null && b.Enabled;
                if (may) b.PerformClick();
                Reply(new { ok = may });
                break;
            case "choose": a.List.SelectedIndex = (int)q["row"]; Reply(new { ok = true }); break;
            case "add": Reply(new { ok = a.Add((string)q["folder"]) }); break;
            case "close": a.Close(); Reply(new { ok = true }); break;
            case "script": Reply(new { got = await Script(a, (string)q["text"]) }); break;
            case "shot": await Shot(a, q); break;
            case "quit": a.Quit(); break;
            default: await Look(a); break;
        }
    }

    static async Task<string> Script(App a, string text) {
        var got = Json.Read<object>(await a.Web.CoreWebView2.ExecuteScriptAsync(text));
        return got == null ? "" : got.ToString();
    }

    static async Task Look(App a) {
        var text = a.SeesPage ? await Script(a, "document.body.innerText") : "";
        var programs = a.Strip.Controls.OfType<Place>().Select(p => new { name = p.Title.Text, button = p.Go.Text, say = p.Said.Text, failed = p.Failed }).ToList();
        var projects = new List<object>();
        for (var i = 0; i < a.List.Items.Count; i++) {
            bool cut;
            var parts = a.Parts(a.List.GetItemRectangle(i), a.Projects[i].Name, out cut);
            projects.Add(new { row = i, name = a.Projects[i].Name, tone = a.Projects[i].Tone, cut, gap = (parts[1].Left - parts[0].Right) / a.Dense });
        }
        var bar = a.Tray.Text;
        Reply(new {
            programs, projects, bar = bar.StartsWith("Naya: ") ? bar.Substring(6) : bar, note = a.SeesPage ? "" : a.Note.Text, page = a.Web == null || a.Web.Source == null ? "" : a.Web.Source.ToString(), text,
            window = a.Visible, windows = a.Pictures.Count(p => p.Visible) + (a.Visible ? 1 : 0), told, side = a.List.Width / a.Dense, main = a.Note.Parent.Width / a.Dense, leaving = a.Question(a.Servers),
            at = Four(a.Bounds), screen = Four(Screen.FromControl(a).WorkingArea), ground = ColorTranslator.ToHtml(a.BackColor).ToLowerInvariant()
        });
    }

    static int[] Four(Rectangle r) { return new[] { r.X, r.Y, r.Width, r.Height }; }

    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr w, IntPtr to, uint how);

    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr w, IntPtr after, int x, int y, int width, int height, uint how);

    /// The window as Windows draws it, also when another one lies over it.
    static async Task Shot(App a, Dictionary<string, object> q) {
        SetWindowPos(a.Handle, IntPtr.Zero, 0, 0, a.Px((int)q["width"]) + a.Width - a.ClientSize.Width, a.Px((int)q["height"]) + a.Height - a.ClientSize.Height, 0x16);
        await Task.Delay(1000);
        using (var shot = new Bitmap(a.Width, a.Height)) {
            using (var g = Graphics.FromImage(shot)) {
                var to = g.GetHdc();
                PrintWindow(a.Handle, to, 2);  // with what the graphics card draws
                g.ReleaseHdc(to);
            }
            shot.Save((string)q["to"], System.Drawing.Imaging.ImageFormat.Png);
        }
        Reply(new { ok = true });
    }
}
#endif
