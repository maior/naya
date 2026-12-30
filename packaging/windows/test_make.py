"""make.py without Windows: only the very part that was looked at is taken, and the icon is one that Windows reads."""
import importlib.util
import io
import struct
import urllib.error
import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("make_windows", HERE / "make.py")
make = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make)


def package():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n in make.TAKES:
            z.writestr(n, n)
        z.writestr("../evil.txt", "x")
    return b.getvalue()


def test_only_the_part_with_the_known_fingerprint_is_taken(tmp_path, monkeypatch):
    f = tmp_path / "part"
    f.write_bytes(package())
    with pytest.raises(SystemExit, match="another file"):
        make.main([str(tmp_path / "to"), "--part", str(f)])
    assert not (tmp_path / "to").exists()
    monkeypatch.setattr(make, "SHA256", make.hashlib.sha256(package()).hexdigest())
    make.unpack(make.known(f.read_bytes()), tmp_path / "app")
    got = {x.relative_to(tmp_path / "app").as_posix() for x in (tmp_path / "app").rglob("*") if x.is_file()}
    assert got == set(make.TAKES.values()) and len(got) == 6 and not (tmp_path / "evil.txt").exists()


def test_the_icon_holds_the_picture_of_naya():
    png = (HERE.parent / "vscode/ext/icon.png").read_bytes()
    ico = make.icon(png)
    kind, count = struct.unpack("<HH", ico[2:6])
    width, height, *_, size, at = struct.unpack("<BBBBHHII", ico[6:22])
    assert (kind, count, width, height) == (1, 1, 128, 128) and ico[at:at + size] == png and at + size == len(ico)


def test_words_that_it_does_not_know_make_nothing(tmp_path, capsys):
    assert make.main([str(tmp_path / "to"), "--what"]) == 2 and make.main([]) == 2
    assert not (tmp_path / "to").exists() and "make.py DIR" in capsys.readouterr().err


def test_a_line_that_breaks_is_tried_again_and_said_when_it_stays_broken(monkeypatch):
    asked = []

    def line(answers):
        def urlopen(url, timeout):
            asked.append(url)
            if isinstance(a := answers.pop(0), Exception):
                raise a
            return io.BytesIO(a)
        monkeypatch.setattr(make.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(make.time, "sleep", lambda s: None)
    line([TimeoutError("timed out"), urllib.error.URLError("reset"), b"part"])
    assert make.fetch() == b"part" and asked == [make.PART] * 3
    line([TimeoutError("timed out")] * 9)
    with pytest.raises(SystemExit, match="timed out.*--part"):
        make.fetch()
    assert len(asked) == 6
