"""The Mac app out of its Swift files, for this kind of Mac: python3 packaging/mac/make.py DIR [--test]

It is signed for this computer only. On another Mac the system warns before it opens (docs/cli-design.md, stage 4).
--test: with Driver.swift, through which the tests press its buttons."""
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLDEST = "13.0"


def main(args):
    test = "--test" in args
    args = [a for a in args if a != "--test"]
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    app = Path(args[0]).resolve() / "Naya.app"
    shutil.rmtree(app, ignore_errors=True)
    (app / "Contents/MacOS").mkdir(parents=True)
    (app / "Contents/Resources").mkdir()
    version = re.search(r'__version__ = "(.*)"', (HERE.parent / "pypi/naya_lang/__init__.py").read_text(encoding="utf-8"))[1]
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": "Naya", "CFBundleExecutable": "Naya", "CFBundleIdentifier": "io.github.maior.naya" + (".test" if test else ""), "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": version, "CFBundleVersion": version, "CFBundleIconFile": "Naya", "LSMinimumSystemVersion": OLDEST,
        "CFBundleLocalizations": ["en", "ko"], "CFBundleDevelopmentRegion": "en", "NSHighResolutionCapable": True,
        **{f"NS{x}UsageDescription": "Your Naya projects and the tools that build them are there." for x in ("RemovableVolumes", "NetworkVolumes", "DocumentsFolder", "DesktopFolder", "DownloadsFolder")},
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True}}))
    icon(HERE.parent / "vscode/ext/icon.png", app / "Contents/Resources/Naya.icns")
    files = [str(f) for f in sorted((HERE / "Naya").glob("*.swift")) if test or f.name != "Driver.swift"]
    machine = subprocess.run(["uname", "-m"], capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["swiftc", "-O", "-swift-version", "5", "-warnings-as-errors", "-target", f"{machine}-apple-macosx{OLDEST}", *(["-D", "TESTING"] if test else []),
                    *files, "-o", str(app / "Contents/MacOS/Naya")], check=True)
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True, capture_output=True)
    print(app)
    return 0


def icon(png, to):
    with tempfile.TemporaryDirectory() as d:
        s = Path(d) / "Naya.iconset"
        s.mkdir()
        for size in (16, 32, 128):
            for scale in (1, 2):
                name = f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"
                subprocess.run(["sips", "-z", str(size * scale), str(size * scale), str(png), "--out", str(s / name)], check=True, capture_output=True)
        subprocess.run(["iconutil", "-c", "icns", str(s), "-o", str(to)], check=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
