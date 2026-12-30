"""Only for the tests: plays the part of a Linux desktop on the D-Bus of the tests. It gets the notices, presses them, and says light or dark."""
import json
import sys
import threading

from gi.repository import Gio, GLib

NOTICES = """<node><interface name="org.freedesktop.Notifications">
<method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="as" direction="in"/><arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/></method>
<signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal></interface></node>"""
LIGHT = """<node><interface name="org.freedesktop.portal.Settings">
<method name="Read"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
<method name="ReadOne"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
<method name="ReadAll"><arg type="as" direction="in"/><arg type="a{sa{sv}}" direction="out"/></method>
<signal name="SettingChanged"><arg type="s"/><arg type="s"/><arg type="v"/></signal><property name="version" type="u" access="read"/></interface></node>"""
PORTAL, WHERE = "/org/freedesktop/portal/desktop", ("org.freedesktop.appearance", "color-scheme")
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
scheme, count = 2, 0


def notify(conn, sender, path, interface, method, given, call):
    global count
    count += 1
    app, _, _, title, text, actions, hints, _ = given.unpack()
    print(json.dumps({"id": count, "app": app, "title": title, "text": text, "actions": actions, "urgent": hints.get("urgency") == 2}), flush=True)
    call.return_value(GLib.Variant("(u)", (count,)))


def light(conn, sender, path, interface, method, given, call):
    if method == "ReadAll":
        call.return_value(GLib.Variant("(a{sa{sv}})", ({WHERE[0]: {WHERE[1]: GLib.Variant("u", scheme)}},)))
    elif given.unpack() != WHERE:
        call.return_dbus_error("org.freedesktop.portal.Error.NotFound", "there is no such setting")
    else:
        v = GLib.Variant("u", scheme)
        call.return_value(GLib.Variant("(v)", (GLib.Variant("v", v) if method == "Read" else v,)))


def do(line):
    global scheme
    q = json.loads(line)
    if "press" in q:
        bus.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "ActionInvoked", GLib.Variant("(us)", (q["press"], "default")))
    if "dark" in q:
        scheme = 1 if q["dark"] else 2
        bus.emit_signal(None, PORTAL, "org.freedesktop.portal.Settings", "SettingChanged", GLib.Variant("(ssv)", (*WHERE, GLib.Variant("u", scheme))))


def listen():
    for line in sys.stdin:
        GLib.idle_add(do, line)


for xml, path, how in ((NOTICES, "/org/freedesktop/Notifications", notify), (LIGHT, PORTAL, light)):
    bus.register_object(path, Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], how, None, None)
for name in ("org.freedesktop.Notifications", "org.freedesktop.portal.Desktop"):
    got = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName", GLib.Variant("(su)", (name, 0)), None, 0, -1, None)
    assert got.unpack() == (1,), name
threading.Thread(target=listen, daemon=True).start()
print("ready", flush=True)
GLib.MainLoop().run()
