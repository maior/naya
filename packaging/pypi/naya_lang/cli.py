"""The commands `naya`, `naya-lens` and `naya-mcp`.

The three parts keep the folder layout they are developed in (naya/, lens/, agent/) and import each other by plain
names. They go on sys.path only in these processes, so installing this puts no `view` or `model` into anyone's imports.
"""
import json
import shutil
import sys
from pathlib import Path

from . import __version__, rust

HERE = Path(__file__).resolve().parent
USAGE = ("usage: naya check|build|run|verify|exe FILE.naya [--out DIR] [-o EXE] [-- PROGRAM ARGS]\n       naya    alone, at a terminal: what runs, what the agent did, and what needs you\n"
         "       naya home [--no-open]    the same as a picture in the browser\n       naya run --calls FILE.naya    put in the requests of its // call comments, open no port\n"
         "       naya run --alone ..   a server without the picture and the agent that come with it\n"
         "       naya watch FILE.naya EVENTS   the picture of a server that writes down what happens (NAYA_EVENTS=EVENTS)\n"
         "       naya watch --try   a test alert to all who are to be told: NAYA_ALERT_SLACK, _EMAIL, _WEBHOOK, _COMMAND\n"
         "       naya setup [--yes]   see whether Rust is there and works, and install it when it is not\n"
         "       naya new NAME   begin a project: naya.toml, a program with a test, and the files for agents and GitHub\n"
         "       naya check|verify|build [NAME], naya run [NAME]   what naya.toml names, or one of it\n"
         "       naya add ADDRESS [--version 1.2.0] [--folder F] [--name N]   the code of another team, out of git into packages/\n"
         "       naya update [NAME [--version 1.3.0] [--take]]   what a new version of it changes here, as a picture too; --take takes it\n"
         "       naya lib FILE.naya [--for rust,python] [-o DIR]   a library for Rust and Python, in dist/\n       naya init    set this folder up for coding agents (AGENTS.md, CLAUDE.md, .mcp.json)\n"
         "       naya ai [NAME [MODEL]]|off   which AI finds repairs and answers an agent fn: ollama, claude, anthropic or company\n"
         "       naya why NAME [--keep N]   what may be done about a program that has stopped: asks the chosen AI, tries what it says, never runs yours again\n"
         "       naya samples [DIR]   copy sample programs to DIR (naya-samples)\n"
         "       naya guide   the language, written for coding agents\n"
         "       naya mcp     MCP server for agents, over stdio\n"
         "       naya lsp     language server for editors, over stdio\n"
         "       naya panel FILE.naya --out DIR   for an editor that starts it: what it shows beside the code"
)
AGENTS = """# Naya code in this project

`.naya` files are written in Naya, a small language that compiles to Rust. It is not Kotlin and not Rust, and you have not seen
it before. Before you write or change any Naya, read the guide: run `naya guide`, or call the MCP tool `guide`.

- Requirements are `// req R1: ..` comments above the functions that implement them; `// test T1 R1: ..` comments say what the
  program must print. Keep both true when you change the code.
- After every change run `naya check FILE.naya` until it says ok, then `naya verify FILE.naya`.
- Below the ok it lists where the program can stop while it runs. Where a request or a file can bring that about, refuse it with a reason first.
- Is there a `naya.toml`? Then `naya verify` runs the tests of everything it names and `naya build` makes it in `dist/`. A new program
  or library is a new line there. Do not call cargo and do not write another build script.
- `NAME.fix.naya`, or the folder `NAME.fix` of a program with several files, holds an answer that a person chose for a stop. Asked to keep it,
  call the MCP tool `chosen`, write it into `NAME.naya` (and its files) as a requirement and a test, and call `chosen` again. Do not change or
  delete the repair itself.
- Do not edit the generated Rust in `out/`; change the Naya and build again. Do not edit `packages/` either: it is the code of others.
  `naya update NAME` shows what a new version changes. Whether it is taken (`--take`), and what `may` allows, the person decides.
- Which AI the project asks (`naya ai`, `by` in `naya.toml`) the person decides too: the code goes there.
- Have an agent that did not write the change verify it: MCP server `naya`, tool `review`. It writes a page (`result.html`) for the
  person, who decides.
"""
PROJECT = {
    "AGENTS.md": AGENTS,
    "CLAUDE.md": "@AGENTS.md\n",
    ".mcp.json": json.dumps({"mcpServers": {"naya": {"command": "naya", "args": ["mcp"]}}}, indent=2) + "\n",
}


def _init():
    """Writes only what is not there; for the rest it says what to add."""
    for name, text in PROJECT.items():
        f = Path(name)
        if not f.exists():
            f.write_text(text, encoding="utf-8")
            print(f"wrote {name}")
        elif f.read_text(encoding="utf-8") == text:
            print(f"{name} is up to date")
        else:
            print(f"{name} is there already and was not changed. Add this to it:\n\n{text}")
    return 0


def _use(*parts):
    sys.path[:0] = [str(HERE / p) for p in parts]


def _utf8():
    """As nayac.driver.utf8, for the commands that need no compiler."""
    for s in (sys.stdin, sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")


def naya():
    _utf8()
    args = sys.argv[1:]
    if not args:
        _use("naya")
        from nayac import home
        if home.wanted():
            return home.main([sys.executable, "-c", "import sys; from naya_lang.cli import naya; sys.exit(naya())"])
    if args[:1] == ["home"]:
        _use("naya")
        from nayac import homepage
        return homepage.main([sys.executable, "-c", "import sys; from naya_lang.cli import naya; sys.exit(naya())"], args[1:])
    if args == ["--version"]:
        print(f"naya-lang {__version__}")
        return 0
    if args[:1] == ["lsp"]:  # for editors; needs no Rust
        _use("naya")
        from nayac import main
        return main(args)
    if args == ["init"]:
        return _init()
    if args[:1] == ["setup"] and args[1:] in ([], ["--yes"]):
        return rust.setup(yes=len(args) == 2)
    if args[:1] == ["new"] and len(args) == 2:
        from .new import new
        return new(args[1], __version__, PROJECT)
    if args[:1] == ["samples"] and len(args) < 3:
        to = Path((args[1:] or ["naya-samples"])[0])
        if to.exists():
            print(f"{to} is there already: name another folder, naya samples DIR", file=sys.stderr)
            return 1
        shutil.copytree(HERE / "samples", to, ignore=shutil.ignore_patterns("__pycache__"))  # pip compiles the .py among them
        print(f"wrote {to}/. Try: naya run {to}/hello/hello.naya")
        return 0
    if args == ["guide"]:
        sys.stdout.write((HERE / "agent/guide.md").read_text(encoding="utf-8"))
        return 0
    if args == ["watch", "--try"] or (args[:1] == ["watch"] and len(args) == 3):  # needs no Rust: it only reads
        _use("agents")
        import keeper
        return keeper.main(args[1:])
    if args[:1] == ["mcp"]:
        del sys.argv[1]
        return mcp()
    if args[:1] in (["add"], ["update"], ["ai"], ["panel"]):  # they need no Rust
        _use("naya")
        from nayac import main
        return main(args)
    if args[:1] not in (["check"], ["build"], ["run"], ["verify"], ["why"]) and (len(args) < 2 or args[0] not in ("exe", "lib")):
        print(USAGE, file=sys.stderr)
        return 2
    builds = args[0] != "check" and (args[0] != "build" or not any(a.endswith(".naya") for a in args))  # build FILE only translates
    if builds and rust.missing(args[0]):
        return 3
    _use("naya")
    from nayac import main
    code = main(args)
    if builds and code in (2, 101):
        rust.hint()
    return code


def lens():
    _utf8()
    _use("lens", "naya")
    import lens as tool
    return tool.main()


def mcp():
    rust.missing("run programs")  # said once on stderr; reading tools still work
    _use("agent")
    import server
    return server.main()
