"""Track J4: the wide generator. J3's programs never clash a name, index a list, call a generic fn or import a file,
so 1000 of them met none of the defects K6 found by hand. The wide generator writes those shapes, over one or more
files, with generated arguments and stdin. The measure of a generator is what it finds: with a K6 fix undone, fuzzing
must find the defect again."""
import functools
import re
import shutil

import fuzz
import pytest
from nayac import driver
from nayac.forms import Forms
from nayac.names import Names
from nayac.nodes import Binary, src_of
from nayac.places import Places

needs_rustc = pytest.mark.skipif(not (shutil.which("rustc") and shutil.which("rustfmt")), reason="needs rustc")
SEEDS = range(150)


@pytest.fixture(scope="module")
def programs():
    return {s: fuzz.generate_wide(s) for s in SEEDS}


def test_a_seed_gives_one_program_and_one_set_of_inputs():
    assert fuzz.generate_wide(3) == fuzz.generate_wide(3) != fuzz.generate_wide(4)
    assert fuzz.inputs(3) == fuzz.inputs(3) != fuzz.inputs(4)


def test_the_j3_generator_is_unchanged():
    """Its seeds are cited in the records: seed 409 must stay the program it was."""
    import gzip
    import json
    from pathlib import Path
    with gzip.open(Path(__file__).parent / "tests/fixtures/k2_fuzz_src.json.gz", "rt", encoding="utf-8") as f:
        frozen = json.load(f)
    assert all(fuzz.generate(int(s)) == src for s, src in frozen.items()) and len(frozen) == 200


def test_almost_every_program_is_valid_naya(programs, healthy):
    bad = []
    for s in programs:
        got = healthy(s)
        if not got.startswith("// Generated"):
            bad.append((s, got))
    assert len(bad) <= len(SEEDS) * 0.05, bad


REACHES = {
    "generic call": r"\b(countOf|largest|firstOr|same|show)\(",
    "returned reference": r"\b(numsOf|tagsOf|ptsOf|kindOf|leadOf|labelOf)\(",
    "loop over a returned reference": r"for \w+ in (numsOf|tagsOf|ptsOf)\(",
    "index": r"\w\[\w",
    "assignment through an index": r"(?m)^\s+\w+\[[^\n]*\] = ",
    "effect inside an index": r"\[(tick|say)\(",
    "find by value": r"samePt\(",
    "struct comparison": r"\{ \(it == ",
    "match on it": r"match it \{",
    "a helper's name": r"\b(let|var) (ix|to_int|sorted_by_key|a[0-2])\b",
    "a Rust keyword": r"\b(let|var|for) (type|move|loop|self|ref|impl)\b",
    "a function's name": r"\b(let|var) (area|describe|tick|say|numsOf)\b",
    "an import": r"(?m)^import ",
    "arguments": r"\bargs\(\)",
    "stdin": r"\breadLines\(\)",
    "a default left out in code": r"\bOpt\(",
    "a default left out in JSON": r"\boptOf\(",
    "an error enum": r"strict\([^\n]* catch \w+ -> match",
}


def test_the_shapes_k6_needed_are_generated(programs):
    main = {s: src[src.index("fn main()"):] for s, src in programs.items()}
    counts = {k: sum(bool(re.search(p, programs[s] if k == "an import" else main[s])) for s in SEEDS)
              for k, p in REACHES.items()}
    assert min(counts.values()) >= 5, counts


def test_a_bundle_is_split_into_its_files():
    src = "import lib\n\nfn main() {\n    print(one())\n}\n//// lib.naya\nfn one() -> Int {\n    return 1\n}\n"
    files = fuzz.split_bundle(src)
    assert list(files) == ["fuzz.naya", "lib.naya"] and files["lib.naya"].startswith("fn one")
    assert list(fuzz.split_bundle("fn main() {\n}\n")) == ["fuzz.naya"]


@needs_rustc
def test_generated_inputs_reach_the_program(tmp_path):
    src = "fn main() {\n    print(args().size)\n    for ln in readLines() {\n        print(ln)\n    }\n}\n"
    one = fuzz.classify(src, tmp_path / "a", inputs=(["x\n", ""], [(), ("1",), ("2", "3")]))
    assert one == {"category": "agree", "key": "", "runs": 6}


def undo(name, monkeypatch):
    if name == "temporaries not fresh":
        monkeypatch.setattr(Names, "fresh_prefix", lambda self, base: base)
    elif name == "helper names not fresh":
        monkeypatch.setattr(Names, "fresh", lambda self, base: base)
    elif name == "shadowed call":
        monkeypatch.setattr(Names, "shadowed", lambda self, fn, call: False)
    elif name == "item depth in find":
        monkeypatch.setattr(Places, "whole", lambda self, *a: False)
    elif name == "optional items":
        real = Forms.optional
        monkeypatch.setattr(Forms, "optional", lambda self, e: "inner" if real(self, e) == "outer" else real(self, e))
    elif name == "op-assign with an effect":
        monkeypatch.setattr(Places, "compound", lambda self, fn, st: isinstance(st.value, Binary)
                            and st.value.op in ("+", "-", "*") and src_of(st.value.left) == src_of(st.target))
    return name


# defect -> the category it must be found as (a "diff" is a wrong answer that rustc accepts)
UNDONE = {"temporaries not fresh": "diff", "helper names not fresh": "rustc_rejected",
          "shadowed call": "rustc_rejected", "item depth in find": "rustc_rejected",
          "optional items": "rustc_rejected", "op-assign with an effect": "diff"}


def rust_of(seed, workdir):
    """The Rust only: rustfmt and the source map (most of the compile time of a long program) are left out."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(driver, "rustfmt", lambda text: (text, False))
        mp.setattr(driver, "locate", lambda *a: {})
        mp.setattr(driver, "remap_spans", lambda *a: {})
        mp.setattr(driver, "lens_model", lambda *a: {})
        try:
            return fuzz.compile_bundle(fuzz.generate_wide(seed), workdir).rust
        except Exception as e:  # noqa: BLE001 - an undone fix may also crash the compiler: that differs too
            return repr(e)


@pytest.fixture(scope="module")
def healthy(tmp_path_factory):
    """seed -> the Rust of the real compiler, worked out once."""
    d = tmp_path_factory.mktemp("healthy")
    return functools.cache(lambda seed: rust_of(seed, d))


@needs_rustc
@pytest.mark.parametrize("name", UNDONE)
def test_fuzzing_finds_an_undone_k6_fix(name, healthy, tmp_path):
    """Only a seed whose Rust the undone fix changes can show it, so only those are built and run. The rarest shape shows
    in about one program of 100, so when the first SEEDS do not have it the next ones are asked."""
    touched, found = 0, None
    for start in range(0, 4 * len(SEEDS), len(SEEDS)):
        with pytest.MonkeyPatch.context() as mp:
            undo(name, mp)
            broken = {s: rust_of(s, tmp_path) for s in range(start, start + len(SEEDS))}
        for seed in [s for s, rust in broken.items() if healthy(s) != rust]:
            touched += 1
            with pytest.MonkeyPatch.context() as mp:
                undo(name, mp)
                r = fuzz.classify(fuzz.generate_wide(seed), tmp_path / "p", inputs=fuzz.inputs(seed))
            if r["category"] == UNDONE[name]:
                found = seed
                break
        if found is not None:
            break
    assert touched, "no program meets the shape"
    assert found is not None, f"not found: {touched} programs differ, none shows it"
    # control: the same seed agrees on the real compiler
    assert fuzz.classify(fuzz.generate_wide(found), tmp_path / "q", inputs=fuzz.inputs(found))["category"] == "agree"
