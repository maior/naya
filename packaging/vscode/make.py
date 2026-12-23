"""Pack ext/ as a .vsix:  python3 make.py OUT_DIR   (uploads nothing; a .vsix is a zip with two extra files)"""
import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
TYPES = '<?xml version="1.0" encoding="utf-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' + "".join(
    f'<Default Extension=".{e}" ContentType="{t}"/>' for e, t in [("json", "application/json"), ("js", "application/javascript"), ("md", "text/markdown"), ("png", "image/png"), ("txt", "text/plain"), ("vsixmanifest", "text/xml")]) + "</Types>"


def manifest(p):
    return f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
<Metadata><Identity Language="en-US" Id="{p['name']}" Version="{p['version']}" Publisher="{p['publisher']}"/>
<DisplayName>{escape(p['displayName'])}</DisplayName><Description xml:space="preserve">{escape(p['description'])}</Description>
<Categories>{escape(','.join(p['categories']))}</Categories>
<Tags>{escape(','.join(p['keywords']))}</Tags><GalleryFlags>Public Preview</GalleryFlags><License>extension/LICENSE-MIT.txt</License><Icon>extension/icon.png</Icon>
<Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="{escape(p['engines']['vscode'])}"/></Properties></Metadata>
<Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation><Dependencies/>
<Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
<Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true"/>
<Asset Type="Microsoft.VisualStudio.Services.Content.Changelog" Path="extension/CHANGELOG.md" Addressable="true"/>
<Asset Type="Microsoft.VisualStudio.Services.Content.License" Path="extension/LICENSE-MIT.txt" Addressable="true"/>
<Asset Type="Microsoft.VisualStudio.Services.Icons.Default" Path="extension/icon.png" Addressable="true"/></Assets>
</PackageManifest>"""


def main(out):
    p = json.loads((HERE / "ext/package.json").read_text(encoding="utf-8"))
    english = json.loads((HERE / "ext/package.nls.json").read_text(encoding="utf-8"))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    to = out / f"{p['name']}-{p['version']}.vsix"
    with zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", TYPES)
        z.writestr("extension.vsixmanifest", manifest({**p, "description": english["description"]}))
        for f in sorted((HERE / "ext").rglob("*")):
            if f.is_file() and not f.name.startswith("."):
                z.write(f, f"extension/{f.relative_to(HERE / 'ext')}")
        for name in ("LICENSE-MIT", "LICENSE-APACHE"):
            z.write(HERE.parents[1] / name, f"extension/{name}.txt")
    print(to)


if __name__ == "__main__":
    main(sys.argv[1])
