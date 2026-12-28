"use strict";
const $ = (s) => document.querySelector(s), still = matchMedia("(prefers-reduced-motion: reduce)");
const make = (tag, text = "", cls = "") => Object.assign(document.createElement(tag), { textContent: text, className: cls });
const say = (what, ...given) => SAY[what].replace(/\{(\d)\}/g, (_, k) => given[k]), english = document.documentElement.lang === "en";
const LONGEST = 40_000;
const paid = (card, times, months) => `{"card": "${card}", "amount": ${times * (english ? 100 : 100_000)}, "months": ${months}}`;
const SENDS = {
  pay: () => [paid("A", 1, 3)],
  over: () => [paid("A", 50, 1)],
  zero: () => [paid("B", 1, 0)],
  rush: (n) => [paid(`C${n}`, 1, 1), 40],
};

// ---- the program runs in a worker, one at a time

const here = new URL(".", location.href).href;
let worker, ready, turn = Promise.resolve();

/** A worker from a blob is under the rule of this page (its Content-Security-Policy); one from a file would be free of it. */
function makeWorker(code) {
  const url = URL.createObjectURL(new Blob([code], { type: "text/javascript" }));
  const w = new Worker(url);
  URL.revokeObjectURL(url);
  return w;
}
function state(is, text) {
  $("#state").dataset.is = is;
  $("#state").textContent = text;
  for (const b of document.querySelectorAll("#run, [data-send]")) b.disabled = is !== "ready";
}
function start() {
  worker?.terminate();
  state("loading", say("starting"));
  worker = makeWorker(`importScripts(${JSON.stringify(here + "worker.js")})`);
  ready = new Promise((ok, no) => {
    worker.onmessage = ({ data }) => {
      if (data.step) state("loading", say("loading"));
      if (data.ready) ok();
      if (data.failed) no(Error(data.failed));
    };
    worker.onerror = (e) => no(Error(e.message));
  });
  ready.then(() => state("ready", say("ready")), () => state("failed", say("failed")));
  worker.postMessage({ start: here });
}
function once(files, longest) {
  return new Promise((ok) => {
    const late = setTimeout(() => ok({ lost: "late" }), longest);
    const end = (x) => (clearTimeout(late), ok(x));
    worker.onmessage = ({ data }) => end(data.answer);
    worker.onerror = () => end({ lost: "deep" });
    worker.postMessage({ files });
  });
}
/** What came of a program: the answer of site/api/worker.py, whatever happens. After a program that breaks the worker there is a new one. */
function ask(files, longest = LONGEST) {
  const mine = turn.then(async () => {
    await ready;
    state("busy", say("busy"));
    const got = await once(files, longest);
    if (!got.lost) return state("ready", say("ready")), got.reason ? { ...got, why: say(got.reason) } : got;
    start();
    await ready;
    const why = { deep: say("deep"), late: say("endless") }[got.lost] ?? `${say("lost")} ${got.lost}`;
    return { kind: "stopped", why, output: "", rust: "" };
  });
  turn = mine.catch(() => {});
  return mine;
}

// ---- the code

let programs = {}, program = "card", files = [], at = 0, sent = [], rushes = 0, wrong = [];

function coloured(text) {
  const out = document.createDocumentFragment();
  let from = 0;
  for (const m of text.matchAll(NAYA)) {
    out.append(text.slice(from, m.index), make("span", m[0], "c-" + ["comment", "text", "word", "number"][m.slice(1).findIndex((g) => g !== undefined)]));
    from = m.index + m[0].length;
  }
  out.append(text.slice(from));
  return out;
}
function drawCode() {
  const text = files[at].text, marked = wrong.filter((e) => e.file === files[at].name).map((e) => e.line);
  $(".sheet pre").replaceChildren(coloured(text), "\n");
  $(".lines").replaceChildren(...text.split("\n").map((_, k) => make("span", k + 1, marked.includes(k + 1) ? "bad" : "")));
  if ($("textarea").value !== text) $("textarea").value = text;
  $("#files").replaceChildren(...files.map((f, k) => {
    const b = make("button", f.name.split("/").pop());
    b.type = "button";
    b.setAttribute("aria-pressed", k === at);
    b.onclick = () => { at = k; drawCode(); };
    return b;
  }));
  $("#again").hidden = files.every((f, k) => f.text === programs[program][k].text);
}
function open(key) {
  program = key;
  files = programs[key].map((f) => ({ ...f }));
  at = 0;
  $("#name").textContent = files[0].name;
  $("#sends").hidden = key !== "card";
  return fresh();
}
/** The program from its beginning: nothing was sent yet but the requests that are written in it. */
function fresh() {
  sent = [];
  wrong = [];
  clear();
  drawCode();
  return go(0);
}

// ---- what came of it

const binOf = (status) => (status === null || status >= 500 ? "stop" : status >= 400 ? "no" : "ok");
const outcomes = (r) => (r.times ? [...(r.answer ?? "").matchAll(/(\d+) x (\d+)/g)].flatMap(([, n, s]) => Array(+n).fill(binOf(+s))) : [binOf(r.status)]);

let newest = 0;
async function go(known) {
  const mine = ++newest;
  const added = sent.map(([body, times], k) => `// call Sent${k + 1}${times ? ` x ${times}` : ""}: POST /pay ${body}\n`).join("");
  let got;
  try {
    got = await ask(files.map((f, k) => (k ? f : { ...f, text: added ? `${f.text.replace(/\n*$/, "\n")}${added}` : f.text })));
  } catch {
    return; // the page says why it could not start
  }
  if (mine !== newest) return;
  wrong = got.kind === "refused" ? got.errors : [];
  const k = files.findIndex((f) => f.name === wrong[0]?.file);
  if (k >= 0) at = k;
  drawCode();
  const requests = got.requests ?? [];
  $("#scene").hidden = !requests.length;
  $("#rust").replaceChildren(coloured(got.rust ?? ""));
  if (got.kind === "refused") show("out");
  if (got.kind === "external") show("rust");
  drawOut(got, requests);
  if (requests.length) await play(requests.slice(known), mine);
}
function drawOut(got, requests) {
  const out = $("#out"), list = make("ul");
  out.replaceChildren();
  const item = (cls, title, ...more) => {
    const li = make("li", "", cls);
    li.append(make("b", title), ...more);
    list.append(li);
  };
  if (got.kind === "refused") for (const e of got.errors) item("is-bad", say("line", e.file, e.line), e.message, ...(e.help ? [make("code", e.help)] : []));
  for (const r of requests) item(`is-${outcomes(r).at(-1) ?? "stop"}`, `${r.method} ${r.target}${r.times ? `  ${say("atOnce", r.times)}` : ""}`, make("code", r.body), `${r.status ?? ""} ${r.answer ?? say("none")}`);
  for (const s of got.asked ?? []) item("", say("asked"), make("code", s.request.trimEnd()), s.answer);
  if (got.kind === "external") out.append(make("p", say("external")));
  if (got.output && !requests.length) out.append(make("pre", got.output));
  if (got.kind === "ran" && !got.output && !requests.length) out.append(make("p", say("nothing")));
  if (got.why) item("is-bad", got.exit ? say("exit", got.exit) : say("stopped"), got.why);
  for (const t of got.tests ?? []) item(t.pass ? "is-ok" : "is-bad", say(t.pass ? "passed" : "missed", t.name), ...(t.pass ? [] : [say("expected", t.expect), make("code", say("got", t.actual ?? say("empty")))]));
  if (list.children.length) out.append(list);
}
function show(side) {
  for (const b of document.querySelectorAll("[data-side]")) b.setAttribute("aria-pressed", b.dataset.side === side);
  $("#out").hidden = side !== "out";
  $("#rust").hidden = side !== "rust";
}

// ---- the picture

function clear() {
  $("#dots").replaceChildren();
  $("#said").textContent = "";
  $(".server").classList.remove("hurt");
  for (const b of document.querySelectorAll("[data-bin]")) { b.querySelector("b").textContent = 0; b.querySelector("i").replaceChildren(); }
}
function ways() {
  const box = $("#scene").getBoundingClientRect(), rect = (s) => $(s).getBoundingClientRect();
  const from = rect(".from svg"), server = rect(".server svg"), y = server.top + server.height / 2 - box.top;
  const inside = `M${from.right - box.left} ${from.top + from.height / 2 - box.top}L${server.left - box.left} ${y}`;
  const out = Object.fromEntries(["ok", "no", "stop"].map((k) => {
    const b = rect(`[data-bin=${k}]`), x = server.right - box.left, to = b.left - box.left, end = b.top + b.height / 2 - box.top, half = (x + to) / 2;
    return [k, `M${x} ${y}C${half} ${y} ${half} ${end} ${to} ${end}`];
  }));
  $("#ways").replaceChildren(...[inside, ...Object.values(out)].map((d) => {
    const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    p.setAttribute("d", d);
    return p;
  }));
  return { inside, out };
}
function land(bin) {
  const b = $(`[data-bin=${bin}]`), n = b.querySelector("b");
  n.textContent = +n.textContent + 1;
  if (b.querySelectorAll("em").length < 40) b.querySelector("i").append(make("em"));
  $(".server").classList.toggle("hurt", bin === "stop");
}
function says(r) {
  if (r.times) {
    const each = ["ok", "no", "stop"].map((k) => [k, outcomes(r).filter((x) => x === k).length]).filter(([, n]) => n);
    return say("came", r.times, each.map(([k, n]) => say(k, n)).join(", "));
  }
  let error = "";
  try { error = JSON.parse(r.answer)?.error ?? ""; } catch { /* an answer need not be JSON */ }
  const bin = binOf(r.status);
  if (error === "the server could not finish this") return say("unfinished");
  return say({ ok: "isOk", no: "isNo", stop: "isStop" }[bin]) + (typeof error === "string" && error && bin !== "ok" ? `: ${error}` : ".");
}
async function play(requests, mine) {
  $("#scene").dataset.moving = "1";
  const path = ways(), many = requests.flatMap((r) => outcomes(r).map((bin) => [r, bin]));
  const gap = Math.min(420, 1500 / many.length);
  await Promise.all(many.map(async ([r, bin], k) => {
    if (!still.matches && !document.hidden) {
      const dot = make("i"), glide = (d, ms) => dot.animate({ offsetPath: [`path("${d}")`, `path("${d}")`], offsetDistance: ["0%", "100%"] }, { duration: ms, easing: "ease-in-out", fill: "both" }).finished;
      await new Promise((ok) => setTimeout(ok, k * gap));
      if (mine !== newest) return;
      $("#dots").append(dot);
      try {
        await glide(path.inside, 620);
        dot.style.background = `var(--${bin})`;
        await glide(path.out[bin], 620);
      } catch { /* the picture was cleared for another program */ }
      dot.remove();
    }
    if (mine === newest) { land(bin); if (!r.times || many[k + 1]?.[0] !== r) $("#said").textContent = says(r); }
  }));
  if (mine === newest) delete $("#scene").dataset.moving;
}

// ---- hands

$("textarea").oninput = (e) => { files[at].text = e.target.value; wrong = []; drawCode(); };
$("textarea").onkeydown = (e) => {
  if (e.isComposing) return;
  const t = e.target, put = (s) => { e.preventDefault(); document.execCommand("insertText", false, s); };
  if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); $("#run").click(); }
  else if (e.key === "Enter" && !e.shiftKey) { const line = t.value.slice(0, t.selectionStart).split("\n").at(-1); put("\n" + /^ */.exec(line)[0] + (line.trimEnd().endsWith("{") ? "    " : "")); }
  else if (e.key === "Tab" && !e.shiftKey) put("    ");
  else if (e.key === "Escape") t.blur();
};
$("#run").onclick = fresh;
$("#again").onclick = () => open(program);
$("#pick").onchange = (e) => { show("out"); open(e.target.value); };
for (const b of document.querySelectorAll("[data-side]")) b.onclick = () => show(b.dataset.side);
for (const b of document.querySelectorAll("[data-send]")) b.onclick = () => {
  const written = (files[0].text.match(/^\/\/ call /gm) ?? []).length + sent.length;
  sent.push(SENDS[b.dataset.send](++rushes));
  go(written);
};
addEventListener("resize", () => { if (!$("#scene").hidden) ways(); });

(async () => {
  start();
  const [card, parts] = await Promise.all([fetch(`card.${document.documentElement.lang}.naya`).then((r) => r.text()), fetch("examples.json").then((r) => r.json())]);
  programs = { card: [{ name: "card.naya", text: card }], ...Object.fromEntries(parts.flatMap((p) => p.items.map((e) => [e.key, e.files]))) };
  $("#pick").append(...parts.map((p) => {
    const g = Object.assign(document.createElement("optgroup"), { label: english ? p.title : p.ko });
    g.append(...p.items.map((e) => new Option(english ? e.title : e.ko, e.key)));
    return g;
  }));
  open("card");
  ways();
})();
