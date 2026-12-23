"""Tests for the Naya Lens spike, run against the real sample-repo (main vs pr-42)."""
import json
import os
import subprocess
import sys

import pytest

import lens

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "sample-repo")


@pytest.fixture(scope="module")
def conn():
    c = lens.open_db(":memory:")
    lens.index(c, REPO, "main")
    lens.index(c, REPO, "pr-42")
    return c


@pytest.fixture(scope="module")
def result(conn):
    return lens.diff(conn, REPO, "main", "pr-42")


def changes_of(result, kind):
    return [c for c in result["changes"] if c["kind"] == kind]


def edges(conn, label):
    return set(conn.execute(
        "SELECT e.src, e.dst FROM edge e JOIN rev r ON r.id = e.rev WHERE r.label = ?",
        (label,)).fetchall())


def test_new_dependency_billing_to_auth_with_evidence(result):
    deps = [c for c in changes_of(result, "new_dependency")
            if c["src"] == "billing" and c["dst"] == "auth"]
    assert len(deps) == 1
    assert deps[0]["severity"] == "red"
    assert any(ev.startswith("src/billing/refund.rs:") for ev in deps[0]["evidence"])


def test_new_effect_db_write_payments_attributed_to_refund(result):
    effs = [c for c in changes_of(result, "new_effect")
            if c["effect"] == "db_write" and c["target"] == "payments"]
    assert [c["symbol"] for c in effs] == ["billing::refund"]
    assert effs[0]["evidence"][0].startswith("src/billing/refund.rs:")
    # control: the pre-existing INSERT into payments (db::insert_payment) is NOT reported
    assert not any(c["symbol"] == "db::insert_payment" for c in changes_of(result, "new_effect"))


def test_new_shared_state_arc_mutex(result):
    shared = changes_of(result, "new_shared_state")
    assert shared, "expected a new shared-state change"
    assert any(c["fact"] == "arc_mutex" and
               (c["symbol"].startswith("notify::") or c["symbol"] == "billing::refund")
               for c in shared)


def test_fact_delta_counts_clone(result):
    deltas = {c["fact"]: c for c in changes_of(result, "fact_delta")}
    assert "clone" in deltas
    assert deltas["clone"]["head"] - deltas["clone"]["base"] == 2


def test_intent_without_test_r12_is_red(result):
    items = [c for c in changes_of(result, "intent_without_test") if c["intent"] == "R-12"]
    assert len(items) == 1
    assert items[0]["severity"] == "red"
    assert items[0]["symbol"] == "billing::refund"
    assert "7일" in items[0]["text"]


def test_comment_does_not_create_edge(conn):
    # refund.rs contains "// TODO: maybe call config:: later" -> no billing->config edge
    assert ("billing", "config") not in edges(conn, "pr-42")
    # control: the real notify->config edge exists, so config edges are detectable at all
    assert ("notify", "config") in edges(conn, "pr-42")


def test_string_with_double_slash_is_not_a_comment(conn):
    # config::webhook_url has "http://localhost..." in a string; the env effect before it must survive
    rows = conn.execute(
        "SELECT f.symbol FROM effect f JOIN rev r ON r.id = f.rev "
        "WHERE r.label='main' AND f.kind='env'").fetchall()
    assert ("config::webhook_url",) in rows


def test_self_diff_has_zero_changes(conn):
    assert lens.diff(conn, REPO, "main", "main")["changes"] == []


def test_existing_edge_indexed_in_both_but_not_in_diff(conn, result):
    assert ("api", "billing") in edges(conn, "main")
    assert ("api", "billing") in edges(conn, "pr-42")
    pairs = {(c["src"], c["dst"]) for c in result["changes"] if c["kind"].endswith("_dependency")}
    assert ("api", "billing") not in pairs
    assert ("billing", "auth") in pairs  # control: diff does report dependencies


def test_baseline_edges_match_spec(conn):
    expected = {("api", "auth"), ("api", "billing"), ("billing", "db"),
                ("billing", "notify"), ("auth", "db"), ("notify", "config")}
    assert expected <= edges(conn, "main")
    assert ("billing", "auth") not in edges(conn, "main")


def run_cli(*args):
    return subprocess.run([sys.executable, os.path.join(HERE, "lens.py"), *args],
                          capture_output=True, text=True, check=True).stdout


def test_cli_json_matches_text():
    text = run_cli("diff", REPO, "main..pr-42")
    data = json.loads(run_cli("diff", REPO, "main..pr-42", "--json"))
    assert data["base"] == "main" and data["head"] == "pr-42"
    assert data["changes"]
    assert text.splitlines()[0] == "구조 변화 (main..pr-42)"
    change_lines = [l for l in text.splitlines()[1:] if l.strip()]
    assert len(change_lines) == len(data["changes"])
    for c in data["changes"]:
        assert c["evidence"][0] in text
    assert text == lens.render_text(data) + "\n" or text == lens.render_text(data)


def test_cli_index_then_diff_with_persistent_db(tmp_path):
    db = str(tmp_path / "lens.db")
    run_cli("index", REPO, "main", "--db", db)
    run_cli("index", REPO, "main", "--db", db)  # idempotent re-index
    out = json.loads(run_cli("diff", REPO, "main..pr-42", "--json", "--db", db))
    assert any(c["kind"] == "new_dependency" for c in out["changes"])


def test_adding_r12_test_clears_intent_warning(tmp_path):
    """Positive control for intent_without_test: once a #[test] named *r12* exists, R-12 is verified."""
    clone = str(tmp_path / "repo")
    subprocess.run(["git", "clone", "-q", "-b", "pr-42", REPO, clone], check=True)
    path = os.path.join(clone, "src", "billing", "refund.rs")
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n#[cfg(test)]\nmod tests {\n    #[test]\n"
                "    fn refund_r12_within_7_days() {\n        assert!(true);\n    }\n}\n")
    git = ["git", "-C", clone, "-c", "user.name=spike", "-c", "user.email=spike@example.invalid"]
    subprocess.run(git + ["commit", "-qam", "test: R-12"], check=True)
    c = lens.open_db()
    res = lens.diff(c, clone, "origin/main", "HEAD")
    assert not [x for x in res["changes"] if x["kind"] == "intent_without_test"]
    links = c.execute("SELECT intent, symbol, kind FROM link l JOIN rev r ON r.id=l.rev "
                      "WHERE r.label='HEAD' ORDER BY kind").fetchall()
    assert ("R-12", "billing::refund_r12_within_7_days", "verifies") in links
    # control: the rest of the semantic diff is still reported
    assert any(x["kind"] == "new_dependency" for x in res["changes"])
