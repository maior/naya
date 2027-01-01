"""The window, its buttons, the pages in it, and what the app tells the desktop."""
import hashlib
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from gi.repository import Gdk, Gio, GLib, Gtk, Pango, WebKit

from . import look
from .core import HOME, Settings, find, locked, say, shell_settings
from .runner import Project, no_dumps, soon

ID = "io.github.maior.naya"
NOTICES = ("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications")
PORTAL = ("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Settings")
NOWHERE = "http://127.0.0.1:1"  # nobody listens there


def here(address):
    try:
        u = urlsplit(address)
        return u.scheme == "http" and u.hostname == "127.0.0.1" and u.username is None
    except ValueError:
        return False


class App(Gtk.Application):
    def __init__(self):
        own = Settings()
        own_id = ID if "naya-app" == HOME.name else f"{ID}.h{hashlib.sha256(str(HOME).encode()).hexdigest()[:12]}"  # other settings: another app
        super().__init__(application_id=own_id, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.settings, self.projects, self.pictures, self.notices = own, [], [], {}
        self.window = self.web = self.naya = self.env = self.colours = None
        self.oops, self.leaving, self.hinted, self._drawn, self._token, self.locked = "", False, False, None, "", True

    # it begins
    def do_startup(self):
        no_dumps()
        Gtk.Application.do_startup(self)
        for name, key, what in (("open", "<Control>o", self.choose), ("close", "<Control>w", lambda: self.window.close()), ("quit", "<Control>q", self.leave)):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda _a, _p, what=what: what())
            self.add_action(a)
            self.set_accels_for_action(f"app.{name}", [key])
        for s in (2, 15):  # Ctrl+C where it was started, and the end of the session
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, s, self._end)
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._bus()

    def do_activate(self):  # also when it is started a second time
        if self.leaving:
            return
        if not self.window:
            self._build()
            self.dress(False)
            for f in self.settings.projects:
                self.projects.append(Project(f, self._changed))
            self._fill(0)
            threading.Thread(target=lambda: soon(self._found, shell_settings(), locked()), daemon=True).start()
        self.front()

    def _found(self, env, locked):
        if self.leaving:
            return
        self.env, self.locked = {**env, **self.settings.env}, locked
        self.naya = self.settings.naya or find("naya", self.env)
        if self.naya:
            for p in self.projects:
                p.open(self.naya, self.env)
        self.draw()

    def front(self):
        if self._token:
            self.window.set_startup_id(self._token)  # so that the desktop knows that a person has asked for it
            self._token = ""
        self.window.present()

    # what it tells the desktop, and what the desktop tells it
    def _bus(self):
        self.bus = self.get_dbus_connection()
        if not self.bus:
            print("naya-app: there is no D-Bus here, so nothing can be told beside the window", file=sys.stderr)
            return
        name, path, interface = NOTICES
        self.bus.signal_subscribe(name, interface, None, path, None, Gio.DBusSignalFlags.NONE, self._pressed)
        name, path, interface = PORTAL
        self.bus.signal_subscribe(name, interface, "SettingChanged", path, "org.freedesktop.appearance", Gio.DBusSignalFlags.NONE, lambda *a: self._light(a[5].unpack()[1:]))

        def read(bus, r):
            try:
                self._light(("color-scheme", bus.call_finish(r).unpack()[0]))
            except GLib.Error:  # this desktop does not say it
                pass
        self.bus.call(name, path, interface, "Read", GLib.Variant("(ss)", ("org.freedesktop.appearance", "color-scheme")), None, Gio.DBusCallFlags.NONE, 5000, None, read)

    def _light(self, said):
        if said[0] == "color-scheme":
            self.dress(said[1] == 1)

    def notify(self, project, title, text, urgent):
        if not self.bus:
            return
        hints = {"urgency": GLib.Variant("y", 2 if urgent else 1), "desktop-entry": GLib.Variant("s", ID)}
        given = GLib.Variant("(susssasa{sv}i)", ("Naya", 0, str(Path(__file__).resolve().parents[1] / "naya.png"), title, GLib.markup_escape_text(text), ["default", say("보기", "Show")], hints, -1))

        def told(bus, r):
            try:
                self.notices[bus.call_finish(r).unpack()[0]] = project
            except GLib.Error as e:
                print(f"naya-app: the desktop took no notice: {e.message}", file=sys.stderr)
        name, path, interface = NOTICES
        self.bus.call(name, path, interface, "Notify", given, GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 5000, None, told)

    def _pressed(self, _bus, _sender, _path, _interface, signal, given):
        got = given.unpack()
        if not got or got[0] not in self.notices or self.leaving:
            return
        if signal == "ActivationToken":
            self._token = got[1]
        elif signal == "ActionInvoked":
            if self.notices[got[0]] in self.projects:
                self.list.select_row(self.list.get_row_at_index(self.projects.index(self.notices[got[0]])))
            self.front()
        elif signal == "NotificationClosed":
            del self.notices[got[0]]

    # the projects
    @property
    def chosen(self):
        r = self.list.get_selected_row()
        return self.projects[r.get_index()] if r and r.get_index() < len(self.projects) else None

    @property
    def servers(self):
        return sum(p.servers for p in self.projects)

    def _changed(self, project, fresh):
        if self.leaving:
            return
        for c in fresh:
            self.notify(project, f"{project.name} · {c['name']}", c["say"] or c["name"], c["kind"] == "need")
        self.draw()

    def add(self, folder):
        self.oops = ""
        if not (Path(folder) / "naya.toml").is_file():
            self.oops = say("그 폴더에는 naya.toml이 없습니다. Naya 프로젝트의 폴더를 여세요", "That folder has no naya.toml. Open the folder of a Naya project")
            self.draw()
            return False
        row = next((i for i, p in enumerate(self.projects) if p.folder == folder), None)
        if row is None:
            row = len(self.projects)
            self.projects.append(Project(folder, self._changed))
            self._save()
            if self.naya:
                self.projects[row].open(self.naya, self.env)
        self._fill(row)
        self.draw()
        return True

    def choose(self):
        def chosen(d, r):
            try:
                self.add(d.select_folder_finish(r).get_path())
            except GLib.Error:  # nothing was chosen
                pass
        Gtk.FileDialog(title=say("프로젝트의 폴더를 고르세요", "Choose the folder of a project")).select_folder(self.window, None, chosen)

    def remove(self):
        p = self.chosen

        def out():
            row = self.projects.index(p)
            p.close()
            del self.projects[row]
            self._fill(min(row, len(self.projects) - 1))
            self._save()
            self.draw()
        if p:
            self.sure(p.servers, out)

    def _save(self):
        self.settings.projects = [p.folder for p in self.projects]
        try:
            self.settings.write()
        except OSError as e:
            self.oops = str(e)

    # how it looks
    def _build(self):
        w = self.window = Gtk.ApplicationWindow(application=self, title="Naya", icon_name=ID)
        w.add_css_class("naya")
        w.connect("close-request", self._closed)
        w.set_default_size(1080, 720)  # GTK itself makes it smaller on a small screen
        w.set_size_request(640, 420)
        self.sign = look.Sign()
        self.sign.set_margin_start(6)
        menu = Gio.Menu()
        menu.append(say("프로젝트 열기", "Open a project"), "app.open")
        menu.append(say("창 닫기 (계속 지켜봅니다)", "Close the window (it goes on watching)"), "app.close")
        menu.append(say("Naya 끝내기", "Quit Naya"), "app.quit")
        head = Gtk.HeaderBar()
        head.pack_start(self.sign)
        head.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text=say("메뉴", "Menu"), primary=True))
        w.set_titlebar(head)

        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE)
        self.list.connect("row-selected", self._selected)
        self.side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=210, hexpand=False)
        self.side.add_css_class("side")
        self.side.append(Gtk.ScrolledWindow(child=self.list, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        under = Gtk.Box(margin_start=6, margin_end=6, margin_top=8, margin_bottom=8)
        opener = Gtk.Button(child=Gtk.Label(label="+  " + say("프로젝트 열기", "Open a project"), xalign=0), hexpand=True)
        opener.connect("clicked", lambda _b: self.choose())
        less = Gtk.Button(label="−", tooltip_text=say("목록에서 빼기. 폴더는 그대로 있습니다", "Take it out of the list. The folder stays"), name="remove")
        less.connect("clicked", lambda _b: self.remove())
        under.append(opener)
        under.append(less)
        self.side.append(under)

        self.note = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, hexpand=True, vexpand=True, selectable=True, can_focus=False)
        self.note.add_css_class("note")
        self.stack = Gtk.Stack(hexpand=True, vexpand=True)
        self.stack.add_named(self.note, "note")
        self.strip = Gtk.Box(spacing=10, margin_start=14, margin_end=14, margin_top=12, margin_bottom=12)
        self.foot = Gtk.ScrolledWindow(child=self.strip, vscrollbar_policy=Gtk.PolicyType.NEVER, visible=False)
        self.foot.add_css_class("foot")
        self.main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        self.main.add_css_class("main")
        self.main.append(self.stack)
        self.main.append(self.foot)
        both = Gtk.Box()
        both.append(self.side)
        both.append(self.main)
        w.set_child(both)
        self.net = WebKit.NetworkSession.new_ephemeral()
        self.net.set_proxy_settings(WebKit.NetworkProxyMode.CUSTOM, WebKit.NetworkProxySettings.new(NOWHERE, ["127.0.0.1"]))  # whatever is on a page, it finds no other computer
        self.net.connect("download-started", lambda _n, d: d.cancel())
        self.web = self._page()
        self.stack.add_named(self.web, "web")

    def dress(self, dark):
        self.colours = look.NIGHT if dark else look.LIGHT
        self.css.load_from_string(look.CSS.format(**self.colours))
        Gtk.Settings.get_default().props.gtk_application_prefer_dark_theme = dark  # the pages hear of it through this
        if not self.window:
            return
        for w in (self.web, *(p.get_child() for p in self.pictures)):
            w.set_background_color(look.colour(self.colours["ground"]))
        self.draw()

    def _fill(self, row):
        self.list.remove_all()
        for _ in self.projects:
            line = Gtk.Box(spacing=9)
            line.append(look.Sign())
            line.append(Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END))
            self.list.append(Gtk.ListBoxRow(child=line))
        self._names()
        self.list.select_row(self.list.get_row_at_index(row) if row >= 0 else None)

    def _names(self):
        for i, p in enumerate(self.projects):
            row = self.list.get_row_at_index(i)
            sign, name = row.get_child().get_first_child(), row.get_child().get_last_child()
            sign.show(p.tone, self.colours)
            if name.get_label() != p.name:
                name.set_label(p.name)
            row.update_property([Gtk.AccessibleProperty.LABEL], [f"{p.name}, {look.TONES[p.tone]}"])  # the shape beside the name, for who does not see it

    def _selected(self, _list, row):
        if row:
            self.oops = ""
            self.draw()

    @property
    def instead(self):
        """What the window has to say instead of a page."""
        if self.oops:
            return self.oops
        if self.naya == "":
            return say("Naya가 없습니다. 터미널에서 이렇게 설치하세요\npip install naya-lang", "There is no Naya. Install it in a terminal\npip install naya-lang")
        p = self.chosen
        if p and p.page and not self.locked:
            return say(f"이 Linux에서는 창 안에 그림을 안전하게 띄울 수 없습니다. 푸는 방법은 packaging/linux/README.md에 있습니다.\n그림은 브라우저에서 보세요: {p.page}",
                       f"This Linux does not let a page be shown safely in a window. packaging/linux/README.md says how to allow it.\nSee the picture in a browser: {p.page}")
        return p.note if p else say("Naya 프로젝트를 여세요", "Open a folder with a Naya project")

    @property
    def sees_page(self):
        return self.stack.get_visible_child_name() == "web"

    def draw(self):
        if self.leaving or not self.window:
            return
        self._names()
        p, words, tone = self.chosen, self.instead, look.worst([p.tone for p in self.projects])
        self.window.set_title(p.name if p else "Naya")
        self.sign.show(tone, self.colours)
        self.sign.set_tooltip_text(look.TONES[tone])
        if self.note.get_label() != words:
            self.note.set_label(words)
        if not words and p and p.page:
            if not (self.web.get_uri() or "").startswith(p.page + "/"):
                self.web.load_uri(p.page + "/")
            self.stack.set_visible_child_name("web")
        else:
            self.stack.set_visible_child_name("note")
        self._programs(p if p and p.page and not self.oops else None)

    def _programs(self, p):
        tiles = [(t, p.button(t), p.runs.get(t["name"])) for t in (p.tiles if p else ()) if p.button(t)]
        now = [(p.folder, t["name"], t["kind"], t["live"], b, r and (r.say, r.failed, bool(r.held))) for t, b, r in tiles]
        if now == self._drawn:
            return  # a button must not be exchanged under the mouse
        self._drawn = now
        had = self.window.get_focus()
        while c := self.strip.get_first_child():
            self.strip.remove(c)
        for t, b, r in tiles:
            answering = t["kind"] == "server" and t["live"]
            place = self._place(p, t["name"], say("답하는 중", "answering") if answering else r.say if r else "", bool(r and r.failed), b, t["kind"] == "server" and not t["live"] and b[1] and not (r and r.held))
            self.strip.append(place)
            if had and had.get_name() == t["name"]:
                place.get_last_child().grab_focus()
        self.foot.set_visible(bool(tiles))

    def _place(self, p, name, said, failed, b, first):
        """The place of one program: its name, what it said last, its button."""
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, spacing=2)
        for text, of in ((name, "name"), (said, "said")):
            line = Gtk.Label(label=text, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=32, width_chars=min(32, len(text)), visible=bool(text))
            line.add_css_class(of)
            words.append(line)
        if failed:
            line.add_css_class("failed")
        line.set_tooltip_text(said or None)
        go = Gtk.Button(label=b[0], sensitive=b[1], name=name, valign=Gtk.Align.CENTER)
        go.update_property([Gtk.AccessibleProperty.LABEL], [f"{name}: {b[0]}"])
        if first:
            go.add_css_class("first")
        go.connect("clicked", lambda _b: p.press(name))
        place = Gtk.Box(spacing=14)
        place.add_css_class("place")
        place.append(words)
        place.append(go)
        return place

    # the pages. They get nothing from the app, for what an AI has written may be on them; a server is started by the buttons only
    def _page(self, **related):
        s = WebKit.Settings(enable_developer_extras=False, enable_webrtc=False, enable_media_stream=False, enable_dns_prefetching=False, javascript_can_open_windows_automatically=True)
        w = WebKit.WebView(settings=s, hexpand=True, vexpand=True, **(related or {"network_session": self.net}))
        w.set_background_color(look.colour(self.colours["ground"]) if self.colours else look.colour(look.LIGHT["ground"]))
        w.connect("decide-policy", self._policy)
        w.connect("permission-request", lambda _w, r: r.deny() or True)
        w.connect("script-dialog", lambda _w, _d: True)
        w.connect("create", self._create)
        w.connect("web-process-terminated", lambda w, _why: w.reload())
        return w

    def _policy(self, _web, d, kind):
        if kind == WebKit.PolicyDecisionType.RESPONSE or here(d.get_navigation_action().get_request().get_uri()):
            return False
        d.ignore()
        return True

    def _create(self, web, action):
        if not here(action.get_request().get_uri()):
            return None
        w = self._page(related_view=web)
        f = Gtk.Window(title="Naya", default_width=1100, default_height=760, child=w, icon_name=ID)
        f.add_css_class("naya")
        w.connect("notify::title", lambda *_: w.get_title() and f.set_title(w.get_title()))
        w.connect("ready-to-show", lambda _w: f.present())
        f.connect("close-request", lambda _f: self.pictures.remove(f))
        self.pictures.append(f)
        return w

    # the end
    def question(self, n):
        return "" if not n else say(f"여기서 켠 서버 {n}개가 함께 꺼집니다", "1 server that was started here ends too" if n == 1 else f"{n} servers that were started here end too")

    def sure(self, n, then):
        if not n:
            then()
            return

        def answered(d, r):
            try:
                if d.choose_finish(r) == 1:
                    then()
            except GLib.Error:  # it was closed
                pass
        Gtk.AlertDialog(message=self.question(n), buttons=[say("취소", "Cancel"), say("끝내기", "End them")], cancel_button=0, default_button=0, modal=True).choose(self.window, None, answered)

    def _closed(self, _window):
        self.window.set_visible(False)
        if not self.hinted:
            self.hinted = True
            self.notify(self.chosen, "Naya", say("계속 지켜봅니다. 창을 다시 보려면 Naya를 한 번 더 켜세요. 끝내기는 창의 메뉴에 있습니다", "It goes on watching. Start Naya once more to see the window; Quit is in its menu"), False)
        return True

    def leave(self):
        if not self.leaving:
            self.sure(self.servers, self._end)

    def _end(self):
        """The servers give the answers that they are making. Who takes longer ends by itself, for its stdin is closed."""
        if self.leaving:
            return True
        self.leaving = True
        if self.bus:  # who starts it now gets a new one, and not this that goes
            self.bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ReleaseName", GLib.Variant("(s)", (self.get_application_id(),)), None, Gio.DBusCallFlags.NONE, 1000, None, None)
        for f in (self.window, *self.pictures):
            if f:
                f.set_visible(False)
        held = [h for p in self.projects for h in p.all]
        for p in self.projects:
            p.close()
        end = time.monotonic() + 4

        def wait():
            if any(not h.over for h in held) and time.monotonic() < end:
                return True
            self.quit()
            return False
        GLib.timeout_add(20, wait)
        return True


def main():
    return App().run(None)
