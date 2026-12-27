"""The development documents: read from the repository as they are now, and nothing but those on the list."""
import re

import documents
import main
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def site():
    with TestClient(main.app, base_url="http://127.0.0.1:9037") as c:
        yield c


def listed(site):
    return [d for g in site.get("/api/documents").json() for d in g["items"]]


def test_the_list_names_every_document_once(site):
    docs = listed(site)
    assert len(docs) >= 15 and len({d["id"] for d in docs}) == len(docs) == len({d["path"] for d in docs})
    assert all(d["title"] and d["says"] and d["kind"] in ("text", "page") for d in docs)
    assert {"usage", "language", "network", "roadmap", "tracks"} <= {d["id"] for d in docs}


def test_no_document_of_the_docs_folder_is_forgotten(site):
    there = {f"docs/{p.name}" for p in (documents.ROOT / "docs").iterdir() if p.suffix in (".md", ".html")}
    assert there - {d["path"] for d in listed(site)} == {"docs/examples.md", "docs/examples.html"}  # the site itself shows those


def test_every_document_opens_with_what_the_file_holds_now(site):
    for d in listed(site):
        got = site.get(f"/api/documents/{d['id']}")
        assert got.status_code == 200, d["id"]
        file = (documents.ROOT / d["path"]).read_text(encoding="utf-8")
        if d["kind"] == "text":
            assert got.json()["text"] == file and file.startswith("#")
            assert site.get(f"/api/documents/{d['id']}/page").status_code == 404
        else:
            assert "text" not in got.json()
            page = site.get(f"/api/documents/{d['id']}/page")
            assert page.text == file and page.headers["content-type"].startswith("text/html") and "sandbox" in page.headers["content-security-policy"]


@pytest.mark.parametrize("name", ["none", "..%2F..%2FREADME.md", "docs%2Fusage.md", "../documents.py", "usage.md", "%2Fetc%2Fhosts"])
def test_nothing_else_can_be_read(site, name):
    assert site.get("/api/documents/usage").status_code == 200
    assert site.get(f"/api/documents/{name}").status_code == 404 and site.get(f"/api/documents/{name}/page").status_code == 404


def test_the_pictures_of_the_documents_can_be_seen_and_nothing_beside_them(site):
    shown = {m for d in listed(site) if d["kind"] == "text" for m in re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", (documents.ROOT / d["path"]).read_text(encoding="utf-8"))}
    assert shown and all(x.startswith("images/") for x in shown)
    for x in shown:
        got = site.get(f"/api/documents/pictures/{x.removeprefix('images/')}")
        assert got.status_code == 200 and got.headers["content-type"] == "image/png" and got.content == (documents.ROOT / "docs" / x).read_bytes()
    for x in ("none.png", "..%2Fusage.md", "..%2Farchitecture.html", "%2Fetc%2Fhosts"):
        assert site.get(f"/api/documents/pictures/{x}").status_code == 404
