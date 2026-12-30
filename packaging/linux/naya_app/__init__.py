"""The Linux app around `naya home`: see README.md beside make.py."""
import gi

for name, version in (("Gdk", "4.0"), ("Graphene", "1.0"), ("Gsk", "4.0"), ("Gtk", "4.0"), ("WebKit", "6.0")):
    gi.require_version(name, version)
