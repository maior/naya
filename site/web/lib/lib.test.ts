import assert from "node:assert/strict";
import { test } from "node:test";
import type { Part } from "./api.ts";
import { indentAfter, outdentBefore, pieces } from "./colour.ts";
import { headings, type Shelf, whither } from "./docs.ts";
import { found } from "./find.ts";

test("the pieces are the text again, each with its kind", () => {
  const text = 'fn f() { // "no" fn\n    let x1 = "fn // ${3}" 42 1.5 fnord\n    "open\n}';
  const got = pieces(text);
  assert.equal(got.map((p) => p.text).join(""), text);
  const of = (kind: string) => got.filter((p) => p.kind === kind).map((p) => p.text);
  assert.deepEqual(of("comment"), ['// "no" fn']);
  assert.deepEqual(of("text"), ['"fn // ${3}"']);
  assert.deepEqual(of("word"), ["fn", "let"]);
  assert.deepEqual(of("number"), ["42", "1.5"]);
  assert.deepEqual(pieces(""), []);
});

test("Enter keeps the indent and opens a block", () => {
  assert.equal(indentAfter("fn main() {"), "    ");
  assert.equal(indentAfter("a\n    print(1)"), "    ");
  assert.equal(indentAfter("    if a { "), "        ");
  assert.equal(indentAfter(""), "");
});

test("a closing brace on an empty line goes one step back", () => {
  assert.equal(outdentBefore("a {\n        "), 4);
  assert.equal(outdentBefore("a {\n  "), 2);
  assert.equal(outdentBefore("a {\n    x "), 0);
  assert.equal(outdentBefore("a {\n"), 0);
});

test("examples are found by every word, in names or code", () => {
  const e = (key: string, ko: string, text: string) => ({ key, ko, title: key, says: "", command: "", output: "", exit: 0, why: "", files: [{ name: "a.naya", text }], checked_clock: false });
  const parts: Part[] = [
    { id: "a", title: "Data", ko: "데이터", items: [e("a/x", "목록", "xs.size"), e("a/y", "맵", "m.keys")] },
    { id: "b", title: "JSON", ko: "JSON", items: [e("b/z", "읽기", "fromJson(text)")] },
  ];
  const keys = (q: string) => found(parts, q).flatMap((p) => p.items.map((x) => x.key));
  assert.deepEqual(keys(""), ["a/x", "a/y", "b/z"]);
  assert.deepEqual(keys("데이터 KEYS"), ["a/y"]);
  assert.deepEqual(keys(" fromjson "), ["b/z"]);
  assert.deepEqual(keys("nothing"), []);
});

const DOCS = [
  { title: "사용", items: [
    { id: "usage", path: "docs/usage.ko.md", kind: "text", title: "사용법", says: "", lang: "ko" },
    { id: "network", path: "docs/network-concurrency-design.md", kind: "text", title: "X3", says: "", lang: "ko" }] },
] satisfies Shelf[];

test("a link of a document leads to its page on the site, or nowhere when there is none", () => {
  const from = "docs/usage.ko.md";
  assert.deepEqual(whither("#3-샘플", from, DOCS), { href: "#3-샘플" });
  assert.deepEqual(whither("https://rustup.rs", from, DOCS), { href: "https://rustup.rs", outside: true });
  assert.deepEqual(whither("network-concurrency-design.md#단계", from, DOCS), { href: "/docs/network#단계" });
  assert.deepEqual(whither("../docs/usage.ko.md", "site/README.md", DOCS), { href: "/docs/usage" });
  assert.deepEqual(whither("examples.md", from, DOCS), { href: "/" });
  assert.deepEqual(whither("../samples/shop/shop.naya", from, DOCS), { path: "samples/shop/shop.naya" });
  assert.deepEqual(whither("javascript:alert(1)", from, DOCS), { path: "javascript:alert(1)" });
});

test("the parts of a document are its headings, outside of code", () => {
  assert.deepEqual(headings("# T\n\n## 1. 설치\n\n```bash\n## no\n```\n### deep\n## `serve` 하나\n## 1. 설치\n"), [
    { id: "1-설치", text: "1. 설치" }, { id: "serve-하나", text: "serve 하나" }, { id: "1-설치-1", text: "1. 설치" }]);
});
