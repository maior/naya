"""The colours of nayac/home.html, so that the window and the page in it are one, and the shape of each tone."""
from gi.repository import Gdk, Graphene, Gsk, Gtk

from .core import say

LIGHT = {"ground": "#f4f6fc", "ink": "#0b1230", "mute": "#525a78", "line": "#d5dbee", "card": "#ffffff", "soft": "#eaeefb", "go": "#1b49d8", "ongo": "#ffffff", "ok": "#0b7a4c", "bad": "#c9203a", "held": "#8b93ae", "on": "#ffffff"}
NIGHT = {"ground": "#070d24", "ink": "#f2f4ff", "mute": "#aab3d4", "line": "#2b3563", "card": "#0f1940", "soft": "#18235a", "go": "#7fa2ff", "ongo": "#070d24", "ok": "#5fe3a6", "bad": "#ff6b80", "held": "#8b95bb", "on": "#0b1230"}

CSS = """
window.naya, window.naya .main, window.naya .note {{ background: {ground}; color: {ink}; }}
window.naya headerbar {{ background: {soft}; color: {ink}; border-bottom: 1px solid {line}; box-shadow: none; min-height: 42px; }}
window.naya headerbar button {{ background: none; border: none; box-shadow: none; color: {ink}; border-radius: 8px; }}
window.naya headerbar button:hover, window.naya headerbar button:checked {{ background: {line}; }}
window.naya .side {{ background: {soft}; border-right: 1px solid {line}; }}
window.naya .side list {{ background: transparent; padding: 6px 0; }}
window.naya .side row {{ margin: 2px 6px; padding: 0 8px; min-height: 34px; border-radius: 7px; border: 1px solid transparent; color: {ink}; }}
window.naya .side row:hover {{ background: alpha({line}, .5); }}
window.naya .side row:selected {{ background: {card}; border-color: {line}; }}
window.naya .side row:focus-visible, window.naya button:focus-visible {{ outline: 2px solid {go}; outline-offset: -2px; }}
window.naya .side button {{ background: none; border: none; box-shadow: none; color: {ink}; border-radius: 8px; }}
window.naya .side button:hover {{ background: {line}; }}
window.naya .note {{ font-size: 17px; padding: 40px; }}
window.naya .foot {{ background: {ground}; border-top: 1px solid {line}; }}
window.naya .place {{ background: {card}; border: 1px solid {line}; border-radius: 10px; padding: 0 12px; min-height: 58px; }}
window.naya .place .name {{ font-weight: 700; color: {ink}; }}
window.naya .place .said {{ color: {mute}; }}
window.naya .place .said.failed {{ color: {bad}; }}
window.naya .place button {{ background: {card}; color: {ink}; border: 1px solid {line}; border-radius: 9px; box-shadow: none; min-width: 60px; min-height: 32px; padding: 0 14px; font-weight: 700; }}
window.naya .place button:hover {{ background: {soft}; }}
window.naya .place button.first {{ background: {go}; border-color: {go}; color: {ongo}; }}
window.naya .place button.first:hover {{ background: mix({go}, {ink}, .15); }}
window.naya .place button:disabled {{ color: {mute}; background: {card}; }}
"""

# A shape and a colour, so that the colour alone never has to say it. The worst comes first
TONES = {"bad": say("봐 주세요", "Needs you"), "work": say("고치는 중", "At work"), "wait": say("알 수 없음", "Unclear"), "good": say("괜찮음", "All well"), "quiet": "Naya"}
NAVY, YELLOW, DISC, RING = "#0b1230", "#ffd23d", "M 8 1 A 7 7 0 1 1 8 15 A 7 7 0 1 1 8 1 Z", "M 8 2 A 6 6 0 1 1 8 14 A 6 6 0 1 1 8 2 Z"


def worst(tones):
    return next((t for t in TONES if t in tones), "quiet")


def dot(x, y, r):
    return f"M {x} {y - r} A {r} {r} 0 1 1 {x} {y + r} A {r} {r} 0 1 1 {x} {y - r} Z"


def strokes(tone, c):
    """[(path in a square of 16, colour, width of the line or 0 for filled)]"""
    if tone == "bad":
        return [("M 8 2 L 14.4 13.6 L 1.6 13.6 Z", c["bad"], 0), ("M 8 2 L 14.4 13.6 L 1.6 13.6 Z", c["bad"], 2), ("M 8 6 L 8 9.4", c["on"], 1.8), (dot(8, 12, 1.1), c["on"], 0)]
    if tone == "work":
        return [(DISC, YELLOW, 0), *((dot(x, 8, 1.2), NAVY, 0) for x in (4.6, 8, 11.4))]
    if tone == "good":
        return [(DISC, c["ok"], 0), ("M 4.8 8.3 L 7.1 10.6 L 11.2 5.7", c["on"], 1.8)]
    if tone == "wait":
        return [(RING, c["held"], 1.8), ("M 5.9 6.4 L 8 4.8 L 10 6.6 L 8 8.4 L 8 9.2", c["mute"], 1.6), (dot(8, 11.4, 1), c["mute"], 0)]
    return [(RING, c["held"], 1.8)]


def colour(text):
    c = Gdk.RGBA()
    c.parse(text)
    return c


class Sign(Gtk.Widget):
    """The shape of a tone."""

    def __init__(self):
        super().__init__(valign=Gtk.Align.CENTER, accessible_role=Gtk.AccessibleRole.PRESENTATION)  # its words are in the name beside it
        self.tone, self.colours = "quiet", LIGHT

    def show(self, tone, colours):
        if (tone, colours) != (self.tone, self.colours):
            self.tone, self.colours = tone, colours
            self.queue_draw()

    def do_measure(self, orientation, for_size):
        return 16, 16, -1, -1

    def do_snapshot(self, s):
        by = min(self.get_width(), self.get_height()) / 16
        s.save()
        s.scale(by, by)
        for path, c, width in strokes(self.tone, self.colours):
            p = Gsk.Path.parse(path)
            if not width:
                s.append_fill(p, Gsk.FillRule.WINDING, colour(c))
                continue
            how = Gsk.Stroke.new(width)
            how.set_line_cap(Gsk.LineCap.ROUND)
            how.set_line_join(Gsk.LineJoin.ROUND)
            if self.tone == "quiet":
                how.set_dash([0.1, 3.67])
            s.append_stroke(p, how, colour(c))
        s.restore()


def places(widget, within):
    """Where a widget stands in another one."""
    ok, r = widget.compute_bounds(within)
    r = r if ok else Graphene.Rect()
    return r.get_x(), r.get_y(), r.get_width(), r.get_height()
