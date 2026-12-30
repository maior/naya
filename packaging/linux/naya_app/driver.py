"""Only in the app of the tests (make.py --test): presses the real buttons, and says what is really on the window."""
import json
import sys
import threading

from gi.repository import GLib

from . import look
from .runner import soon
from .window import App


class Driven(App):
    def __init__(self):
        super().__init__()
        self.told, self.hinted = [], True

    def do_activate(self):
        first = not self.window
        App.do_activate(self)
        if first:
            threading.Thread(target=self._listen, daemon=True).start()

    def notify(self, project, title, text, urgent):
        self.told.append(f"{title}: {text}")
        App.notify(self, project, title, text, urgent)

    def sure(self, n, then):
        then()

    def _listen(self):
        for line in sys.stdin:
            soon(self._answer, json.loads(line))

    def _reply(self, **what):
        print(json.dumps(what), flush=True)

    def _answer(self, q):
        try:
            getattr(self, "on_" + q.pop("do"))(**q)
        except Exception as e:
            self._reply(ok=False, error=repr(e))
            raise

    def on_press(self, id):
        def under(w):
            yield w
            c = w.get_first_child()
            while c:
                yield from under(c)
                c = c.get_next_sibling()
        b = next((w for w in under(self.window) if w.get_name() == id and w.get_mapped()), None)
        may = bool(b and b.is_sensitive())
        if may:
            b.emit("clicked")
        self._reply(ok=may)

    def on_choose(self, row):
        self.list.select_row(self.list.get_row_at_index(row))
        self._reply(ok=True)

    def on_add(self, folder):
        self._reply(ok=self.add(folder))

    def on_close(self):
        self.window.close()
        self._reply(ok=True)

    def on_quit(self):
        self.leave()

    def on_notify(self, title, text):
        App.notify(self, None, title, text, False)
        self._reply(ok=True)

    def on_shot(self, to, width, height):
        self.window.set_default_size(width, height)
        GLib.timeout_add(700, lambda: self._reply(ok=True) and False)

    def _script(self, text, then):
        def got(w, r):
            try:
                then(w.evaluate_javascript_finish(r).to_string())
            except GLib.Error as e:
                then("" if self.leaving else f"error: {e.message}")
        self.web.evaluate_javascript(text, -1, None, None, None, got)

    def on_script(self, text):
        self._script(text, lambda got: self._reply(got=got))

    def on_look(self):
        if self.sees_page:
            self._script("document.body ? document.body.innerText : ''", self._tell)
        else:
            self._tell("")

    def _tell(self, text):
        programs, place = [], self.strip.get_first_child()
        while place:
            name, said = place.get_first_child().get_first_child(), place.get_first_child().get_last_child()
            programs.append({"name": name.get_label(), "button": place.get_last_child().get_label(), "say": said.get_label(), "failed": said.has_css_class("failed")})
            place = place.get_next_sibling()
        projects = []
        for i, p in enumerate(self.projects):
            row = self.list.get_row_at_index(i)
            sign, name = row.get_child().get_first_child(), row.get_child().get_last_child()
            s, n = look.places(sign, self.window), look.places(name, self.window)
            projects.append({"row": i, "name": name.get_label(), "tone": sign.tone, "cut": name.get_layout().is_ellipsized(), "gap": n[0] - s[0] - s[2]})
        self._reply(programs=programs, projects=projects, bar=self.sign.get_tooltip_text() or "", note="" if self.sees_page else self.note.get_label(), page=self.web.get_uri() or "", text=text,
                    window=self.window.get_visible(), windows=sum(f.get_visible() for f in (self.window, *self.pictures)), told=self.told, side=self.side.get_width(), main=self.main.get_width(),
                    leaving=self.question(self.servers), size=[self.window.get_width(), self.window.get_height()], ground=self.colours["ground"])


def main():
    return Driven().run(None)
