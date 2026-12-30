using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Web.Script.Serialization;

/// What `naya home` tells its page (nayac/homepage.py), as far as the app needs it. What it means has been decided there, in Naya.
class State {
    public class Head { public string tone = "", name = ""; }
    public class Tile { public string name = "", kind = "", say = "", tone = ""; public bool live = false; }
    public class Card { public string kind = "", name = "", say = ""; }
    public string title = "";
    public Head head = null;
    public List<Tile> tiles = new List<Tile>();
    public List<Card> cards = new List<Card>();

    /// The cards that somebody has to hear of: something needs a person, or the agent has mended something. How often is no news, only that.
    public static List<Card> News(State before, State after) {
        if (before == null) return new List<Card>();
        return after.cards.Where(c => (c.kind == "need" || c.kind == "did")
            && !before.cards.Any(o => o.kind == c.kind && o.name == c.name && (c.kind == "need" || o.say == c.say))).ToList();
    }
}

static class Words {
    public static bool Korean = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "ko";
    public static string Say(string ko, string en) { return Korean ? ko : en; }
}

static class Json {
    static JavaScriptSerializer It() { return new JavaScriptSerializer { MaxJsonLength = int.MaxValue }; }
    public static T Read<T>(string text) { return It().Deserialize<T>(text); }
    public static string Write(object x) { return It().Serialize(x); }
}

/// The settings of the app: a file, so that a person can read it. naya: "" is the one that a terminal finds. env: goes before what Windows says.
class Settings {
    public string naya = "";
    public List<string> projects = new List<string>();
    public Dictionary<string, string> env = new Dictionary<string, string>();

    public static readonly string Folder = Environment.GetEnvironmentVariable("NAYA_APP_HOME")
        ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Naya");
    static string At { get { return Path.Combine(Folder, "settings.json"); } }

    public static Settings Read() {
        try {
            var s = Json.Read<Settings>(File.ReadAllText(At));
            if (s != null && s.naya != null && s.projects != null && s.env != null) return s;
        } catch (Exception) { }  // there is none yet, or somebody has written something else into it
        return new Settings();
    }

    public void Write() {
        Directory.CreateDirectory(Folder);
        var parts = new[] { "env", "naya", "projects" }.Zip(new object[] { env, naya, projects }, (k, v) => "  \"" + k + "\": " + Json.Write(v));
        File.WriteAllText(At + ".new", "{\n" + string.Join(",\n", parts) + "\n}\n");
        if (File.Exists(At)) File.Replace(At + ".new", At, null); else File.Move(At + ".new", At);
    }
}

static class Find {
    /// The naya of a terminal, or one that pip has put where a terminal does not look.
    public static string Naya(IDictionary<string, string> env) {
        string path;
        env.TryGetValue("PATH", out path);
        var home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        var folders = (path ?? "").Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries).Select(p => p.Trim(' ', '"')).ToList();
        folders.Add(Path.Combine(home, ".local", "bin"));
        folders.AddRange(Pythons(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Python")));
        folders.AddRange(Pythons(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Python")));
        foreach (var f in folders) {
            try {
                var it = Path.Combine(f, "naya.exe");
                if (Path.IsPathRooted(it) && File.Exists(it)) return it;
            } catch (ArgumentException) { }  // PATH may hold anything
        }
        return "";
    }

    static IEnumerable<string> Pythons(string folder) {
        if (!Directory.Exists(folder)) return new string[0];
        return Directory.GetDirectories(folder, "Python*").OrderByDescending(d => d, StringComparer.OrdinalIgnoreCase).Select(d => Path.Combine(d, "Scripts"));
    }
}
