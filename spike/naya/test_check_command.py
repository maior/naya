"""`naya check FILE`: what an editor asks at every save. Errors only: writes nothing, and a file without main is fine."""
import pytest
from nayac import main

LIB = "struct P(a: Int)\nfn half(p: P) -> Int {\n    return p.a / 2\n}\n"


def check(tmp_path, monkeypatch, capsys, text, cmd="check"):
    (tmp_path / "lib.naya").write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    code = main([cmd, "lib.naya"])
    return code, capsys.readouterr(), sorted(p.name for p in tmp_path.iterdir())


def test_a_file_without_main_is_fine_and_nothing_is_written(tmp_path, monkeypatch, capsys):
    code, out, left = check(tmp_path, monkeypatch, capsys, LIB)
    assert (code, out.err, left) == (0, "", ["lib.naya", "out"]) and "ok" in out.out


def test_building_it_still_needs_main(tmp_path, monkeypatch, capsys):
    code, out, _ = check(tmp_path, monkeypatch, capsys, LIB, "build")
    assert code == 1 and "no 'fn main()' found" in out.err


def test_errors_are_found_with_their_place(tmp_path, monkeypatch, capsys):
    code, out, left = check(tmp_path, monkeypatch, capsys, LIB.replace("p.a / 2", '"no"'))
    assert code == 1 and out.err.startswith("lib.naya:3:") and left == ["lib.naya", "out"]


def test_names_rust_cannot_keep_apart_are_found_too(tmp_path, monkeypatch, capsys):
    two = LIB + "fn aB() {\n}\nfn a_b() {\n}\n"
    assert check(tmp_path, monkeypatch, capsys, two)[0] == 1  # a later step than the type check


COMMANDS = ("check", "build", "run", "verify", "exe")


def refused(tmp_path, monkeypatch, capsys, cmd, name):
    before = sorted(p.name for p in tmp_path.iterdir())
    monkeypatch.chdir(tmp_path)
    code, out = main([cmd, name]), capsys.readouterr()
    assert code == 1 and out.out == "" and sorted(p.name for p in tmp_path.iterdir()) == before
    return out.err


@pytest.mark.parametrize("cmd", COMMANDS)
def test_a_file_that_is_not_there_is_told_in_one_line(tmp_path, monkeypatch, capsys, cmd):
    assert refused(tmp_path, monkeypatch, capsys, cmd, "gone.naya") == "cannot read gone.naya: there is no such file\n"


def test_a_folder_and_a_file_that_is_no_text_are_told_too(tmp_path, monkeypatch, capsys):
    (tmp_path / "folder").mkdir()
    (tmp_path / "photo.naya").write_bytes(b"\xff\xd8\xff\xe0")
    assert refused(tmp_path, monkeypatch, capsys, "check", "folder") == "cannot read folder: it is a folder\n"
    assert refused(tmp_path, monkeypatch, capsys, "check", "photo.naya") == "cannot read photo.naya: it is not text in UTF-8\n"
