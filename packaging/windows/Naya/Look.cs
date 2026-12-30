using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Microsoft.Win32;

/// The colours of nayac/home.html, so that the window and the page in it are one.
class Colours {
    public Color Ground, Ink, Mute, Line, Card, Soft, Go, Ok, Bad, Held;
    public bool Dark;

    static Color C(string s) { return ColorTranslator.FromHtml(s); }

    public static readonly Colours Light = new Colours { Ground = C("#f4f6fc"), Ink = C("#0b1230"), Mute = C("#525a78"), Line = C("#d5dbee"), Card = C("#ffffff"), Soft = C("#eaeefb"), Go = C("#1b49d8"), Ok = C("#0b7a4c"), Bad = C("#c9203a"), Held = C("#8b93ae") };
    public static readonly Colours Night = new Colours { Dark = true, Ground = C("#070d24"), Ink = C("#f2f4ff"), Mute = C("#aab3d4"), Line = C("#2b3563"), Card = C("#0f1940"), Soft = C("#18235a"), Go = C("#7fa2ff"), Ok = C("#5fe3a6"), Bad = C("#ff6b80"), Held = C("#8b95bb") };

    public static bool WindowsIsDark {
        get {
            try { return (int)Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 1) == 0; } catch (Exception) { return false; }
        }
    }
}

/// What a tone of `naya home` looks like: a shape and a colour, so that the colour alone never has to say it. The worst comes first.
class Tone {
    public string Name, Words;
    public static readonly Tone[] All = {
        new Tone { Name = "bad", Words = global::Words.Say("봐 주세요", "Needs you") },
        new Tone { Name = "work", Words = global::Words.Say("고치는 중", "At work") },
        new Tone { Name = "wait", Words = global::Words.Say("알 수 없음", "Unclear") },
        new Tone { Name = "good", Words = global::Words.Say("괜찮음", "All well") },
        new Tone { Name = "quiet", Words = "Naya" },
    };
    public static Tone Of(string name) { return All.FirstOrDefault(t => t.Name == name) ?? All.Last(); }
    public static Tone Worst(IEnumerable<string> names) { return All.FirstOrDefault(t => names.Contains(t.Name)) ?? All.Last(); }

    static readonly Color navy = ColorTranslator.FromHtml("#0b1230"), yellow = ColorTranslator.FromHtml("#ffd23d");

    /// Drawn in a square of 16, at any size.
    public void Draw(Graphics g, RectangleF at, Colours c) {
        var was = g.Save();
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.TranslateTransform(at.X, at.Y);
        g.ScaleTransform(at.Width / 16, at.Height / 16);
        if (Name == "bad") {
            using (var path = new GraphicsPath())
            using (var pen = new Pen(c.Bad, 2) { LineJoin = LineJoin.Round }) {
                path.AddPolygon(new[] { new PointF(8, 2), new PointF(14.4f, 13.6f), new PointF(1.6f, 13.6f) });
                Fill(g, c.Bad, () => path); g.DrawPath(pen, path);
            }
            Lines(g, c.Dark ? navy : Color.White, 1.8f, new PointF(8, 6), new PointF(8, 9.4f)); Dot(g, c.Dark ? navy : Color.White, 8, 12, 1.1f);
        } else if (Name == "work") {
            Dot(g, yellow, 8, 8, 7);
            foreach (var x in new[] { 4.6f, 8, 11.4f }) Dot(g, navy, x, 8, 1.2f);
        } else if (Name == "good") {
            Dot(g, c.Ok, 8, 8, 7);
            Lines(g, c.Dark ? navy : Color.White, 1.8f, new PointF(4.8f, 8.3f), new PointF(7.1f, 10.6f), new PointF(11.2f, 5.7f));
        } else {
            using (var pen = new Pen(c.Held, 1.8f) { DashStyle = Name == "quiet" ? DashStyle.Dot : DashStyle.Solid }) g.DrawEllipse(pen, 2, 2, 12, 12);
            if (Name == "wait") { Lines(g, c.Mute, 1.6f, new PointF(5.9f, 6.4f), new PointF(8, 4.8f), new PointF(10, 6.6f), new PointF(8, 8.4f), new PointF(8, 9.2f)); Dot(g, c.Mute, 8, 11.4f, 1); }
        }
        g.Restore(was);
    }

    static void Fill(Graphics g, Color c, Func<GraphicsPath> path) { using (var b = new SolidBrush(c)) g.FillPath(b, path()); }
    static void Dot(Graphics g, Color c, float x, float y, float r) { using (var b = new SolidBrush(c)) g.FillEllipse(b, x - r, y - r, 2 * r, 2 * r); }
    static void Lines(Graphics g, Color c, float width, params PointF[] p) {
        using (var pen = new Pen(c, width) { StartCap = LineCap.Round, EndCap = LineCap.Round, LineJoin = LineJoin.Round }) g.DrawLines(pen, p);
    }

    [DllImport("user32.dll")] static extern bool DestroyIcon(IntPtr h);

    /// For the notification area. Its ground is that of the taskbar, which has a setting of its own: the filled shapes are seen on both.
    public Icon Sign(int size) {
        using (var b = new Bitmap(size, size)) {
            using (var g = Graphics.FromImage(b)) Draw(g, new RectangleF(0, 0, size, size), Colours.Light);
            var h = b.GetHicon();
            try { using (var i = Icon.FromHandle(h)) return (Icon)i.Clone(); } finally { DestroyIcon(h); }
        }
    }
}

/// The place of one program: its name, what it said last, its button.
class Place : Panel {
    public readonly Label Title = new Label(), Said = new Label();
    public readonly Button Go = new RoundButton();
    public bool Failed;
    public Color Ground { get { return c.Card; } }
    readonly Colours c;

    public Place(string name, string say, bool failed, Press b, bool first, Colours c, Font font, Func<int, int> px) {
        this.c = c; Failed = failed;
        DoubleBuffered = true; BackColor = c.Ground; Margin = new Padding(0, 0, px(10), 0);
        Title.Text = name; Title.Font = new Font(font, FontStyle.Bold); Title.ForeColor = c.Ink;
        Said.Text = say; Said.Font = font; Said.ForeColor = failed ? c.Bad : c.Mute; Said.AutoEllipsis = true;
        foreach (var l in new[] { Title, Said }) { l.UseMnemonic = false; l.BackColor = c.Card; l.TextAlign = ContentAlignment.MiddleLeft; Controls.Add(l); }
        Look.Dress(Go, c, first);
        Go.Text = b.Title; Go.Enabled = b.May; Go.Font = Title.Font; Go.Name = name; Go.AccessibleName = name + ": " + b.Title;
        Controls.Add(Go);
        int line = px(22), text = Math.Min(px(260), Math.Max(Wide(Title), say == "" ? 0 : Wide(Said)) + px(6)), button = Math.Max(px(84), TextRenderer.MeasureText(Go.Text, Go.Font).Width + px(28));
        Size = new Size(px(14) + text + px(14) + button + px(12), px(58));
        Title.SetBounds(px(12), say == "" ? px(18) : px(7), text, line);
        Said.SetBounds(px(12), px(29), text, line); Said.Visible = say != "";
        Go.SetBounds(Width - px(12) - button, px(12), button, px(34));
    }

    static int Wide(Label l) { return TextRenderer.MeasureText(l.Text, l.Font).Width; }

    protected override void OnPaint(PaintEventArgs e) {
        e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
        using (var path = Look.Rounded(new RectangleF(0.5f, 0.5f, Width - 1.5f, Height - 1.5f), 10))
        using (var fill = new SolidBrush(c.Card))
        using (var pen = new Pen(c.Line)) { e.Graphics.FillPath(fill, path); e.Graphics.DrawPath(pen, path); }
    }
}

/// A flat button with the round corners that the buttons of the page have.
class RoundButton : Button {
    bool over, down;

    protected override void OnMouseEnter(EventArgs e) { over = true; base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { over = down = false; base.OnMouseLeave(e); }
    protected override void OnMouseDown(MouseEventArgs e) { down = true; base.OnMouseDown(e); }
    protected override void OnMouseUp(MouseEventArgs e) { down = false; base.OnMouseUp(e); }

    protected override void OnPaint(PaintEventArgs e) {
        var g = e.Graphics;
        g.Clear(Parent.BackColor == Color.Transparent || !(Parent is Place) ? Parent.BackColor : ((Place)Parent).Ground);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        var c = !Enabled || !over ? BackColor : down ? FlatAppearance.MouseDownBackColor : FlatAppearance.MouseOverBackColor;
        using (var path = Look.Rounded(new RectangleF(0.5f, 0.5f, Width - 1.5f, Height - 1.5f), Height / 4f))
        using (var fill = new SolidBrush(c)) {
            g.FillPath(fill, path);
            if (FlatAppearance.BorderSize > 0) using (var pen = new Pen(FlatAppearance.BorderColor)) g.DrawPath(pen, path);
            if (Focused && ShowFocusCues) using (var pen = new Pen(ForeColor, 2)) { g.TranslateTransform(2, 2); g.ScaleTransform((Width - 4f) / Width, (Height - 4f) / Height); g.DrawPath(pen, path); g.ResetTransform(); }
        }
        var how = TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix | (TextAlign == ContentAlignment.MiddleLeft ? TextFormatFlags.Left : TextFormatFlags.HorizontalCenter);
        var room = TextAlign == ContentAlignment.MiddleLeft ? new Rectangle(Height / 5, 0, Width - Height / 5, Height) : ClientRectangle;
        TextRenderer.DrawText(g, Text, Font, room, Enabled ? ForeColor : Color.FromArgb((ForeColor.R + c.R) / 2, (ForeColor.G + c.G) / 2, (ForeColor.B + c.B) / 2), how);
    }
}

static class Look {
    public static GraphicsPath Rounded(RectangleF r, float by) {
        var p = new GraphicsPath();
        p.AddArc(r.X, r.Y, 2 * by, 2 * by, 180, 90); p.AddArc(r.Right - 2 * by, r.Y, 2 * by, 2 * by, 270, 90);
        p.AddArc(r.Right - 2 * by, r.Bottom - 2 * by, 2 * by, 2 * by, 0, 90); p.AddArc(r.X, r.Bottom - 2 * by, 2 * by, 2 * by, 90, 90);
        p.CloseFigure();
        return p;
    }

    public static void Dress(Button b, Colours c, bool first) {
        b.FlatStyle = FlatStyle.Flat; b.UseVisualStyleBackColor = false; b.UseMnemonic = false; b.Cursor = Cursors.Hand;
        b.BackColor = first ? c.Go : c.Card; b.ForeColor = first ? (c.Dark ? c.Ground : Color.White) : c.Ink;
        b.FlatAppearance.BorderColor = first ? c.Go : c.Line; b.FlatAppearance.BorderSize = 1;
        b.FlatAppearance.MouseOverBackColor = first ? ControlPaint.Dark(c.Go, 0.02f) : c.Soft; b.FlatAppearance.MouseDownBackColor = first ? ControlPaint.Dark(c.Go, 0.1f) : c.Line;
    }

    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr w, int what, ref int on, int size);

    public static void Frame(Form f, bool dark) {
        var on = dark ? 1 : 0;
        try { DwmSetWindowAttribute(f.Handle, 20, ref on, 4); } catch (Exception) { }  // an older Windows keeps its own frame
    }
}
