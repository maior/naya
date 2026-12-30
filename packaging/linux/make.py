"""The Linux app: python3 packaging/linux/make.py DIR [--menu]    makes DIR/Naya, start naya-app there

Nothing is built: it is Python for the GTK of the system. --menu: also puts it into the menu of your programs.
--test: with driver.py, through which the tests press its buttons."""
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ID = "io.github.maior.naya"
START = """#!/usr/bin/python3 -I
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
sys.dont_write_bytecode = True
from naya_app.{part} import main

sys.exit(main())
"""


def main(args):
    test, menu = "--test" in args, "--menu" in args
    args = [a for a in args if a not in ("--test", "--menu")]
    if len(args) != 1 or args[0].startswith("-"):
        print(__doc__, file=sys.stderr)
        return 2
    app = Path(args[0]).resolve() / "Naya"
    shutil.rmtree(app, ignore_errors=True)
    (app / "naya_app").mkdir(parents=True)
    for f in sorted((HERE / "naya_app").glob("*.py")):
        if test or f.name != "driver.py":
            shutil.copyfile(f, app / "naya_app" / f.name)
    shutil.copyfile(HERE.parent / "vscode/ext/icon.png", app / "naya.png")
    start = app / "naya-app"
    start.write_text(START.format(part="driver" if test else "window"), encoding="utf-8")
    start.chmod(0o755)
    if menu:
        entry = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications" / f"{ID}.desktop"
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(desktop(start, app / "naya.png"), encoding="utf-8")
        print(entry)
    print(start)
    return 0


def desktop(start, icon):
    quoted = "".join("\\" + c if c in '"`$\\' else "%%" if c == "%" else c for c in str(start)).replace("\\", "\\\\")  # the file has rules for its text, and Exec= has more
    return (f'[Desktop Entry]\nType=Application\nName=Naya\nComment=Watches the servers that were made with Naya\nComment[ko]=Naya로 만든 서버를 지켜봅니다\nExec="{quoted}"\n'
            f"Icon={str(icon).replace(chr(92), chr(92) * 2)}\nTerminal=false\nCategories=Development;\nStartupNotify=true\nStartupWMClass={ID}\n")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
