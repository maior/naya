"""The Windows app out of its C# files: python packaging/windows/make.py DIR [--test] [--part FILE]    makes DIR/Naya, start Naya.exe there

The compiler is the one that comes with Windows. One part is fetched from nuget.org: Microsoft's own, which puts a web page into a window.
--part: that file, when it was fetched before. --test: with Driver.cs, through which the tests press its buttons."""
import hashlib
import http.client
import io
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSION = "1.0.4443.33"
SHA256 = "a570cb0767db31c525040c4f889aa32cedbd71ff92d5fc2e0e98b85f9530d44b"  # looked at on 2026-12-30
PART = f"https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{VERSION}/microsoft.web.webview2.{VERSION}.nupkg"
LIBRARIES = ("Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll")
TAKES = {**{f"lib/net462/{n}": n for n in LIBRARIES}, "LICENSE.txt": "WebView2-LICENSE.txt",
         **{f"runtimes/win-{m}/native/WebView2Loader.dll": f"runtimes/win-{m}/native/WebView2Loader.dll" for m in ("x86", "x64", "arm64")}}
SYSTEM = ("System.dll", "System.Core.dll", "System.Drawing.dll", "System.Windows.Forms.dll", "System.Web.Extensions.dll")


def main(args):
    test, part = "--test" in args, None
    args = [a for a in args if a != "--test"]
    if "--part" in args[:-1]:
        i = args.index("--part")
        part = Path(args[i + 1])
        del args[i:i + 2]
    if len(args) != 1 or args[0].startswith("-"):
        print(__doc__, file=sys.stderr)
        return 2
    data = known(part.read_bytes() if part else fetch())
    app = Path(args[0]).resolve() / "Naya"
    shutil.rmtree(app, ignore_errors=True)
    unpack(data, app)
    version = re.search(r'__version__ = "(.*)"', (HERE.parent / "pypi/naya_lang/__init__.py").read_text(encoding="utf-8"))[1]
    shutil.copy(HERE / "Naya/app.config", app / "Naya.exe.config")
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "naya.ico").write_bytes(icon((HERE.parent / "vscode/ext/icon.png").read_bytes()))
        (Path(d) / "Version.cs").write_text(f'[assembly: System.Reflection.AssemblyVersion("{version}")]\n[assembly: System.Reflection.AssemblyTitle("Naya")]\n[assembly: System.Reflection.AssemblyProduct("Naya")]\n'
                                            '[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.7.2", FrameworkDisplayName = "")]\n', encoding="utf-8")
        files = [str(f) for f in sorted((HERE / "Naya").glob("*.cs")) if test or f.name != "Driver.cs"]
        subprocess.run([compiler(), "/nologo", "/target:winexe", "/optimize+", "/warnaserror+", "/codepage:65001", "/utf8output", f"/out:{app / 'Naya.exe'}", f"/win32icon:{Path(d) / 'naya.ico'}",
                        f"/win32manifest:{HERE / 'Naya/app.manifest'}", *(["/define:TESTING"] if test else []), *(f"/r:{n}" for n in SYSTEM), *(f"/r:{app / n}" for n in LIBRARIES),
                        *files, str(Path(d) / "Version.cs")], check=True)
    print(app / "Naya.exe")
    return 0


def compiler():
    return str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe")


def fetch():
    for again in (2, 5, 0):
        try:
            with urllib.request.urlopen(PART, timeout=30) as r:
                return r.read()
        except (OSError, http.client.HTTPException) as e:
            why = e
        time.sleep(again)
    sys.exit(f"make.py: {PART} could not be fetched: {why}. Nothing was made. A file that you have goes in with --part FILE")


def known(data):
    if hashlib.sha256(data).hexdigest() != SHA256:
        sys.exit("make.py: this is another file than the part that was looked at. Nothing was made")
    return data


def unpack(data, app):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name, to in TAKES.items():
            (app / to).parent.mkdir(parents=True, exist_ok=True)
            (app / to).write_bytes(z.read(name))


def icon(png):
    """An .ico that holds this square PNG as it is."""
    size = struct.unpack(">I", png[16:20])[0]
    return struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), 22) + png


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
