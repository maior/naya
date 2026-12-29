"""Which AI is asked: a person chooses it once (nayac/ai.py), and no other one ever hears of the program. No real AI is asked here: servers of
this file answer in the place of ollama, of Anthropic and of an address of the company."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import tomllib
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from nayac import ai, driver, project, saying
from test_agent import SERVER

KEY = "sk-ant-key-of-the-test"
TOML = 'name = "shop"\nversion = "0.1.0"\n\n[programs]\nshop = "shop.naya"\n'


class Fake:
    """An AI at an address. models: {name: what it reads at once}, as ollama tells them; far: those that run at somebody else's."""
    def __init__(self, says="ready", stop="end_turn", status=200, models=None, far=(), to=None):
        self.says, self.stop, self.status, self.models, self.far, self.to = says, stop, status, models or {}, far, to
        self.asked, self.heads, self.paths = [], [], []

    def __enter__(self):
        me = self

        class Here(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def give(self, status, what):
                body = json.dumps(what).encode()
                self.send_response(status)
                if status in (301, 302, 307, 308):
                    self.send_header("location", me.to)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                me.paths.append(self.path)
                if self.path == "/api/tags":
                    self.give(200, {"models": [{"name": n, "model": n, "size": 5 * 10**9, **({"remote_host": "https://ollama.com:443"} if n in me.far else {})} for n in me.models]})
                elif self.path == "/api/ps":
                    self.give(200, {"models": [{"name": n, "model": n, "context_length": c} for n, c in me.models.items() if n not in me.far]})
                else:
                    self.give(404, {})

            def do_POST(self):
                q = json.loads(self.rfile.read(int(self.headers["content-length"])))
                me.paths.append(self.path)
                if self.path == "/api/generate":
                    return self.give(200, {"done": True})
                me.asked.append(q)
                me.heads.append({k.lower(): v for k, v in self.headers.items()})
                if me.status != 200:
                    return self.give(me.status, {"error": {"type": "authentication_error", "message": "words_of_the_server"}})
                self.give(200, {"content": [{"type": "thinking", "thinking": "hm"}, {"type": "text", "text": me.says}], "stop_reason": me.stop, "usage": {"input_tokens": 9}})
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), Here)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.at = f"http://127.0.0.1:{self.s.server_port}"
        return self

    def __exit__(self, *_):
        self.s.shutdown()
        self.s.server_close()


@pytest.fixture(autouse=True)
def bare(monkeypatch, tmp_path):
    """No AI of this computer: neither a key nor a sign-in nor an ollama that runs here."""
    for k in ("NAYA_AI", "NAYA_AI_URL", "NAYA_AI_MODEL", "NAYA_AI_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:9")
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
    monkeypatch.setattr(ai.shutil, "which", lambda name: None)
    monkeypatch.setattr(ai, "ANTHROPIC", "http://127.0.0.1:9/v1/messages")
    monkeypatch.setattr(saying, "at_terminal", lambda: False)
    (tmp_path / "naya.toml").write_text(TOML)
    (tmp_path / "shop.naya").write_text("fn main() {\n    print(1)\n}\n")
    monkeypatch.chdir(tmp_path)


def settings():
    p = project.read(Path("naya.toml"))
    return p.ai, p.by, p.model


# ---------------------------------------------------------------- choosing
def test_ollama_is_chosen_after_it_has_answered(monkeypatch, capfd):
    with Fake(models={"qwen3:30b": 65536}) as f:
        monkeypatch.setenv("OLLAMA_HOST", f.at)
        assert driver.main(["ai", "ollama", "qwen3:30b"]) == 0
        assert len(f.asked) == 1 and f.asked[0]["model"] == "qwen3:30b"
    assert settings() == ("ask", "ollama", "qwen3:30b")
    assert "does not leave this computer" in capfd.readouterr().out


def test_the_only_model_of_ollama_needs_no_name_and_of_several_one_is_to_be_named(monkeypatch, capfd):
    with Fake(models={"a:1": 65536, "b:2": 65536}) as f:
        monkeypatch.setenv("OLLAMA_HOST", f.at)
        assert driver.main(["ai", "ollama"]) == 1 and not f.asked
        told = capfd.readouterr()
        assert "naya ai ollama a:1" in told.err and "b:2" in told.err and settings()[1] is None
        del f.models["b:2"]
        assert driver.main(["ai", "ollama"]) == 0 and settings()[2] == "a:1"


def test_a_model_that_ollama_does_not_have_is_not_fetched(monkeypatch, capfd):
    with Fake(models={"a:1": 65536}) as f:
        monkeypatch.setenv("OLLAMA_HOST", f.at)
        assert driver.main(["ai", "ollama", "c:3"]) == 1
        assert "/api/pull" not in f.paths and not f.asked
    assert "ollama pull c:3" in capfd.readouterr().err and settings()[1] is None


def test_an_ollama_that_reads_too_little_is_not_chosen_and_it_says_what_to_change(monkeypatch, capfd):
    with Fake(models={"a:1": 4096}) as f:
        monkeypatch.setenv("OLLAMA_HOST", f.at)
        assert driver.main(["ai", "ollama"]) == 1 and not f.asked
    told = capfd.readouterr().err
    assert "4096" in told and "OLLAMA_CONTEXT_LENGTH=" in told and settings()[1] is None


@pytest.mark.parametrize("name, far", [("gemma4:cloud", ()), ("gpt-oss:120b-cloud", ()), ("plain:1", ("plain:1",))])
def test_a_model_of_ollama_that_runs_elsewhere_is_told_as_that(monkeypatch, capfd, name, far):
    with Fake(models={name: 65536}, far=far) as f:
        monkeypatch.setenv("OLLAMA_HOST", f.at)
        assert driver.main(["ai", "ollama", name]) == 0
    told = capfd.readouterr().out
    assert "does not leave" not in told and "leaves this computer" in told


def test_the_key_goes_to_anthropic_and_nowhere_else(monkeypatch, capfd):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    with Fake() as f:
        monkeypatch.setattr(ai, "ANTHROPIC", f.at + "/v1/messages")
        assert driver.main(["ai", "anthropic"]) == 0
        assert f.heads[0]["x-api-key"] == KEY and KEY not in json.dumps(f.asked)
    told = capfd.readouterr()
    assert settings() == ("ask", "anthropic", None) and "leaves this computer" in told.out
    assert KEY not in told.out + told.err + Path("naya.toml").read_text()


def test_a_key_that_is_refused_is_not_chosen_and_never_shown(monkeypatch, capfd):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    with Fake(status=401) as f:
        monkeypatch.setattr(ai, "ANTHROPIC", f.at + "/v1/messages")
        assert driver.main(["ai", "anthropic"]) == 1
    told = capfd.readouterr()
    assert "401 (authentication_error)" in told.err and "words_of" not in told.err and KEY not in told.out + told.err and Path("naya.toml").read_text() == TOML


@pytest.mark.parametrize("args", [["anthropic", KEY], [KEY], ["ollama", KEY]])
def test_a_key_that_is_typed_is_not_written_and_not_said_again(capfd, args):
    assert driver.main(["ai", *args]) == 2
    told = capfd.readouterr()
    assert "ANTHROPIC_API_KEY" in told.err and KEY not in told.out + told.err and Path("naya.toml").read_text() == TOML


def test_a_key_does_not_follow_to_another_address(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    with Fake() as other, Fake(status=307, to=other.at + "/v1/messages") as f:
        monkeypatch.setattr(ai, "ANTHROPIC", f.at + "/v1/messages")
        assert driver.main(["ai", "anthropic"]) == 1 and len(f.asked) == 1
        f.status = 302
        assert driver.main(["ai", "anthropic"]) == 1 and len(f.asked) == 2
        assert not other.asked and not other.paths


def test_the_address_of_the_company_and_its_program(monkeypatch, tmp_path, capfd):
    with Fake() as f:
        monkeypatch.setenv("NAYA_AI_URL", f.at + "/v1/messages")
        assert driver.main(["ai", "company"]) == 1 and "NAYA_AI_MODEL" in capfd.readouterr().err
        monkeypatch.setenv("NAYA_AI_MODEL", "ours")
        assert driver.main(["ai", "company"]) == 0
        assert f.asked[0]["model"] == "ours" and "x-api-key" not in f.heads[0]
    assert f.at not in Path("naya.toml").read_text() and settings()[1] == "company"
    (tmp_path / "ours.py").write_text("import sys\nopen('heard', 'w').write(sys.stdin.read())\nprint('ready')\n")
    monkeypatch.setenv("NAYA_AI", f'"{sys.executable}" "{tmp_path / "ours.py"}"')
    assert driver.main(["ai", "company"]) == 0  # the program counts before the address


def test_what_is_not_there_cannot_be_chosen(capfd):
    for by, word in (("ollama", "ollama"), ("claude", "claude"), ("anthropic", "ANTHROPIC_API_KEY"), ("company", "NAYA_AI")):
        assert driver.main(["ai", by]) == 1
        assert word in capfd.readouterr().err
    assert driver.main(["ai", "gpt"]) == 2 and Path("naya.toml").read_text() == TOML


def test_without_a_choice_it_only_shows_what_is_there_and_asks_nobody(monkeypatch, capfd):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    with Fake(models={"a:1": 65536}) as f, Fake() as paid:
        monkeypatch.setenv("OLLAMA_HOST", f.at)
        monkeypatch.setattr(ai, "ANTHROPIC", paid.at)
        assert driver.main(["ai"]) == 0
        assert not f.asked and not paid.asked and "/api/generate" not in f.paths
    told = capfd.readouterr().out
    assert "a:1" in told and "naya ai anthropic" in told and KEY not in told and Path("naya.toml").read_text() == TOML


def test_at_a_terminal_a_number_chooses_and_enter_leaves_all_as_it_is(monkeypatch, capfd):
    monkeypatch.setattr(ai, "person", lambda: True)
    with Fake(models={"a:1": 65536, "b:2": 65536}) as f:
        monkeypatch.setenv("OLLAMA_HOST", f.at)
        monkeypatch.setattr("builtins.input", lambda *_: "")
        assert driver.main(["ai"]) == 0 and not f.asked and settings()[1] is None
        monkeypatch.setattr("builtins.input", lambda *_: "77")
        assert driver.main(["ai"]) == 2 and not f.asked
        monkeypatch.setattr("builtins.input", lambda *_: "2")
        capfd.readouterr()
        assert driver.main(["ai"]) == 0
        assert " 2 " in next(ln for ln in capfd.readouterr().out.splitlines() if "b:2" in ln) and settings()[2] == "b:2"


def test_off_takes_the_choice_back_with_what_needs_it(monkeypatch, capfd):
    Path("naya.toml").write_text(TOML + '\n[agents]\nai = "ask"\nby = "ollama"  # ours\nmodel = "a:1"\nheal = "refuse"\nai_calls = 5\n\n[agents.alerts]\nurgent = ["slack"]\n')
    assert driver.main(["ai", "off"]) == 0
    p = project.read(Path("naya.toml"))
    assert (p.ai, p.by, p.model, p.heal, p.ai_calls) == ("off", None, None, "off", 5) and p.alerts["urgent"] == ("slack",)
    assert "heal" in capfd.readouterr().out


def test_without_a_project_it_says_where_the_choice_would_stand(capfd):
    Path("naya.toml").unlink()
    assert driver.main(["ai", "claude"]) == 1 and "naya new" in capfd.readouterr().err
    assert driver.main(["ai"]) == 0


# ---------------------------------------------------------------- naya.toml
@pytest.mark.parametrize("text", [TOML, TOML + "\n[agents]\n", TOML + '\n[agents]\nwatch = true # yes\nmodel = "old"\nai = "off"\n[agents.alerts]\ninfo = []\n',
                                  TOML.replace("\n", "\r\n"), '[agents.alerts]\ninfo = []\n' + TOML.replace("name", "\n[x]\nname", 1), TOML.rstrip("\n")])
def test_only_these_lines_of_naya_toml_change(text):
    new = ai.written(text, {"ai": "ask", "by": "ollama", "model": "a:1"})
    was, now = tomllib.loads(text), tomllib.loads(new)
    assert now["agents"] == {**was.get("agents", {}), "ai": "ask", "by": "ollama", "model": "a:1"} and {**now, "agents": 0} == {**was, "agents": 0}
    assert all(ln in new for ln in text.splitlines() if not ln.startswith(("ai", "model")))
    assert "model" not in tomllib.loads(ai.written(new, {"model": None}))["agents"]


def test_what_it_cannot_change_it_leaves(capfd):
    with pytest.raises(ai.NoAnswer):
        ai.written(TOML.replace("[programs]", "agents = {ai = \"off\"}\n[programs]"), {"ai": "ask"})


@pytest.mark.parametrize("line, says", [('key = "k"', "environment"), ('by = "gpt"', "ollama"), ('model = 3', "model"), ('url = "http://x"', "NAYA_AI_URL"), ('model = "sk-ant-x"', "environment")])
def test_naya_toml_holds_the_name_and_never_a_key_or_an_address(line, says):
    Path("naya.toml").write_text(TOML + f'\n[agents]\nai = "ask"\n{line}\n')
    with pytest.raises(project.ProjectError) as e:
        settings()
    assert says in str(e.value) and "sk-ant" not in str(e.value)
    Path("naya.toml").write_text(TOML + '\n[agents]\nai = "ask"\nby = "ollama"\nmodel = "a:1"\n')
    assert settings() == ("ask", "ollama", "a:1")


# ---------------------------------------------------------------- asking
def test_only_the_chosen_one_is_asked(monkeypatch):
    """All of them are there, and each choice reaches its own."""
    with Fake("o", models={"a:1": 65536}) as o, Fake("k") as k, Fake("c") as c:
        env = {"OLLAMA_HOST": o.at, "ANTHROPIC_API_KEY": KEY, "NAYA_AI_URL": c.at, "NAYA_AI_MODEL": "ours", "NAYA_AI_KEY": "of the company"}
        monkeypatch.setattr(ai, "ANTHROPIC", k.at)
        for n, (choice, said) in enumerate(((ai.Choice("ollama", "a:1"), "o"), (ai.Choice("anthropic"), "k"), (ai.Choice("company"), "c")), 1):
            assert ai.ask(choice, "the guide", "why?", env) == said
            assert len(o.asked) + len(k.asked) + len(c.asked) == n
        assert "x-api-key" not in o.heads[0] and k.heads[0]["x-api-key"] == KEY and c.heads[0]["x-api-key"] == "of the company"
        assert all(f.asked[0]["system"] == "the guide" and f.asked[0]["messages"] == [{"role": "user", "content": "why?"}] for f in (o, k, c))


def test_one_that_does_not_answer_is_not_replaced_by_another(monkeypatch):
    with Fake() as k:
        monkeypatch.setattr(ai, "ANTHROPIC", k.at)
        with pytest.raises(ai.NoAnswer):
            ai.ask(ai.Choice("ollama", "a:1"), "", "why?", {"OLLAMA_HOST": "127.0.0.1:9", "ANTHROPIC_API_KEY": KEY})
        assert not k.asked and ai.ask(ai.Choice("anthropic"), "", "why?", {"ANTHROPIC_API_KEY": KEY}) == "ready"


@pytest.mark.parametrize("how, says", [({"stop": "max_tokens"}, "whole"), ({"stop": "refusal"}, "refus"), ({"status": 500}, "500"), ({"says": ""}, "nothing")])
def test_half_an_answer_is_none(monkeypatch, how, says):
    with Fake(**how) as k:
        monkeypatch.setattr(ai, "ANTHROPIC", k.at)
        with pytest.raises(ai.NoAnswer, match=says) as e:
            ai.ask(ai.Choice("anthropic"), "", "why?", {"ANTHROPIC_API_KEY": KEY})
        assert KEY not in str(e.value) and e.value.told("ko") != str(e.value)


def test_a_question_that_is_longer_than_the_model_reads_is_not_sent():
    with Fake(models={"a:1": 32768}) as f:
        env = {"OLLAMA_HOST": f.at}
        assert ai.ask(ai.Choice("ollama", "a:1"), "g" * 40000, "why?", env) == "ready"
        with pytest.raises(ai.NoAnswer, match="32768"):
            ai.ask(ai.Choice("ollama", "a:1"), "g" * 90000, "why?", env)
        assert len(f.asked) == 1


def test_what_stands_in_the_environment_counts_without_a_choice():
    """As before `naya ai`: the program of the company, then its address, then the claude that is signed in."""
    def by(**env):
        return ai.chosen(None, env).by
    assert by(NAYA_AI="x", NAYA_AI_URL="y") == by(NAYA_AI_URL="y") == "company" and by() == by(ANTHROPIC_API_KEY=KEY) == "claude"
    Path("naya.toml").write_text(TOML + '\n[agents]\nby = "ollama"\nmodel = "a:1"\n')
    assert ai.chosen(project.read(Path("naya.toml")), {"NAYA_AI": "x"}) == ai.Choice("ollama", "a:1")


# ---------------------------------------------------------------- agent fn
def handed(by, model=None, agents=True, **env):
    Path("naya.toml").write_text(TOML + f'\n[agents]\nby = "{by}"\n' + (f'model = "{model}"\n' if model else ""))
    return ai.handed(agents, env)


def test_a_program_with_an_agent_fn_gets_the_same_ai():
    assert handed("ollama", "a:1", OLLAMA_HOST="127.0.0.1:77", NAYA_AI="other", NAYA_AI_KEY="old", HOME="h") == {
        "OLLAMA_HOST": "127.0.0.1:77", "HOME": "h", "NAYA_AI_URL": "http://127.0.0.1:77/v1/messages", "NAYA_AI_MODEL": "a:1"}
    got = handed("anthropic", ANTHROPIC_API_KEY=KEY, NAYA_AI_CALLS="5")
    assert (got["NAYA_AI_URL"], got["NAYA_AI_KEY"], got["NAYA_AI_CALLS"]) == (ai.ANTHROPIC, KEY, "5") and got["NAYA_AI_MODEL"].startswith("claude-")
    own = {"NAYA_AI_URL": "http://ours", "NAYA_AI_MODEL": "m", "NAYA_AI_KEY": "k"}
    assert handed("company", **own) == own


def test_a_program_without_one_gets_no_key(capfd):
    assert "NAYA_AI_KEY" not in handed("anthropic", agents=False, ANTHROPIC_API_KEY=KEY)
    assert "NAYA_AI_KEY" in handed("anthropic", ANTHROPIC_API_KEY=KEY)


def test_the_signed_in_claude_answers_no_agent_fn_and_that_is_told(capfd):
    assert handed("claude", NAYA_AI_URL="http://other", HOME="h") == {"HOME": "h"}
    assert "agent fn" in capfd.readouterr().err


def test_without_a_choice_the_program_gets_its_environment_as_it_is():
    env = {"NAYA_AI_URL": "http://ours", "NAYA_AI": "x"}
    assert ai.handed(True, env) == env


@pytest.mark.skipif(shutil.which("cargo") is None, reason="needs Rust")
@pytest.mark.parametrize("how", ["alone", "watched", "once"])
def test_naya_run_gives_the_chosen_ai_to_the_program(monkeypatch, tmp_path, how):
    """All the ways in which naya run starts a program: a server alone, one with its keeper, and a program that ends."""
    if os.name == "nt" and how != "once":  # there --held does not end a server yet
        pytest.skip("needs the terminal of a Mac or of Linux")
    monkeypatch.undo()
    main = SERVER[SERVER.index("    serve(PORT)"):]
    src = SERVER.replace(main, '    print(help(book, "lee", "hello").text)\n}\n') if how == "once" else SERVER.replace("PORT", "0")
    (tmp_path / "shop.naya").write_text(src)
    with Fake("no tool, just words", models={"a:1": 65536}) as f, Fake() as other:
        (tmp_path / "naya.toml").write_text(TOML + '\n[agents]\nby = "ollama"\nmodel = "a:1"\n')
        env = {**os.environ, "OLLAMA_HOST": f.at, "NAYA_AI_URL": other.at, "NAYA_AI_MODEL": "other"}
        p = subprocess.Popen([sys.executable, str(Path(driver.__file__).parents[1] / "naya.py"), "run", "--held", *(["--alone"] if how == "alone" else []), "shop.naya"], cwd=tmp_path, env=env,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            if how == "once":
                p.wait(100)
            else:
                port = next(m[1] for ln in p.stderr if (m := re.search(r"serving on .*:(\d+)", ln)))
                urllib.request.urlopen(f"http://127.0.0.1:{port}/help/lee", data=b"hello", timeout=60).read()
        finally:
            p.communicate(timeout=20)  # its stdin closes: that ends it
        assert f.asked and f.asked[0]["model"] == "a:1" and not other.asked
