"""One SQLite file holds what a program is, what happened in it and what is known about its subject (onefile.py)."""
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "ab"), str(HERE.parent / "naya")]
import onefile

SHOP = HERE.parents[1] / "samples/shop/shop.naya"
pytestmark = pytest.mark.skipif(not shutil.which("cargo"), reason="needs the Rust toolchain")


@pytest.fixture(scope="module")
def file(tmp_path_factory):
    d = tmp_path_factory.mktemp("one")
    onefile.collect(SHOP, d / "shop.sqlite3", d / "work")
    return d / "shop.sqlite3"


def test_a_refusal_leads_to_its_function_requirement_and_facts(file):
    (r,) = [r for r in onefile.explain(file, "shop") if "only 4 salmon left" in r["event"]]
    assert r["function"] == "place" and r["requirements"] == ["R1: an order is taken only when there is enough, and the stock goes down with it"]
    assert r["path"] == ["main", "place"]
    assert r["about"] == {"salmon": ["salmon is a fish (product sheet 31)"]}


def test_what_is_not_known_is_left_out(file):
    (r,) = [r for r in onefile.explain(file, "shop") if "product tea" in r["event"]]
    assert r["function"] == "product" and r["about"] == {}


def test_the_tables_are_those_of_logos(file):
    db = sqlite3.connect(file)
    assert db.execute("PRAGMA user_version").fetchone() == (1,)
    assert {t for t, in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")} == {"namespace", "node", "edge"}
    types = dict(db.execute("SELECT type, count(*) FROM node GROUP BY type"))
    assert {"function", "external function", "requirement", "test", "event", "concept"} <= types.keys()
    assert db.execute("SELECT count(*) FROM edge e WHERE NOT EXISTS (SELECT 1 FROM node n WHERE n.node_id = e.source_id) OR NOT EXISTS (SELECT 1 FROM node n WHERE n.node_id = e.target_id)").fetchone() == (0,)
    db.close()
