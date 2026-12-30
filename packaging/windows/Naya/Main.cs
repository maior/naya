using System;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;

static class Program {
    [STAThread]
    static void Main(string[] args) {
        #if TESTING
        if (args.Length == 2 && args[0] == "--lang") Words.Korean = args[1].StartsWith("ko");
        #endif
        string own;
        using (var h = SHA256.Create()) own = "Naya-" + BitConverter.ToString(h.ComputeHash(Encoding.UTF8.GetBytes(Settings.Folder.ToLowerInvariant()))).Replace("-", "").Substring(0, 24);
        bool first;
        for (var tries = 0; tries < 40; tries++) {
            using (var front = new EventWaitHandle(false, EventResetMode.AutoReset, own, out first)) {
                if (first) { Run(front); return; }
                front.Set();  // it runs already: that one comes forward
                Thread.Sleep(400);
                if (!front.WaitOne(0)) return;  // it has heard. If not, it is just ending: this one takes its place
            }
        }
    }

    static void Run(EventWaitHandle front) {
        Together.Begin();
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new App(front));
    }
}
