"use strict";
const $ = (s) => document.querySelector(s), still = matchMedia("(prefers-reduced-motion: reduce)");
const make = (tag, text = "", cls = "") => Object.assign(document.createElement(tag), { textContent: text, className: cls });
const LONGEST = 40_000;
const SENDS = {
  pay: () => ['{"card": "A", "amount": 100000, "months": 3}'],
  over: () => ['{"card": "A", "amount": 5000000, "months": 1}'],
  zero: () => ['{"card": "B", "amount": 100000, "months": 0}'],
  rush: (n) => [`{"card": "C${n}", "amount": 100000, "months": 1}`, 40],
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
  state("loading", "브라우저 안에 실행기를 켜고 있습니다");
  worker = makeWorker(`importScripts(${JSON.stringify(here + "worker.js")})`);
  ready = new Promise((ok, no) => {
    worker.onmessage = ({ data }) => {
      if (data.step) state("loading", "Naya를 넣고 있습니다");
      if (data.ready) ok();
      if (data.failed) no(Error(data.failed));
    };
    worker.onerror = (e) => no(Error(e.message));
  });
  ready.then(() => state("ready", "이 브라우저 안에서 도는 중"), () => state("failed", "켜지 못했습니다. 웹 서버를 거쳐 열었는지, 최신 브라우저인지 확인해 주세요."));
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
    state("busy", "실행 중");
    const got = await once(files, longest);
    if (!got.lost) return state("ready", "이 브라우저 안에서 도는 중"), got;
    start();
    await ready;
    const why = got.lost === "deep" ? "브라우저에서는 여기까지입니다. 함수가 자기를 너무 깊이 불렀습니다. 설치하면 더 깊이 돌 수 있습니다."
      : got.lost === "late" ? "너무 오래 걸려서 멈췄습니다. 끝나지 않는 반복이 있는지 보세요." : `Naya가 이 프로그램을 처리하지 못했습니다. ${got.lost}`;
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
  if (got.kind === "refused") for (const e of got.errors) item("is-bad", `${e.file} ${e.line}번째 줄`, e.message, ...(e.help ? [make("code", e.help)] : []));
  for (const r of requests) item(`is-${outcomes(r).at(-1) ?? "stop"}`, `${r.method} ${r.target}${r.times ? `  ${r.times}건을 한꺼번에` : ""}`, make("code", r.body), `${r.status ?? ""} ${r.answer ?? "답 없음"}`);
  for (const s of got.asked ?? []) item("", "다른 서버에 물은 것", make("code", s.request.trimEnd()), s.answer);
  if (got.kind === "external") out.append(make("p", "다른 Rust 코드를 쓰는 예제라 여기서는 만들어진 Rust만 보입니다."));
  if (got.output && !requests.length) out.append(make("pre", got.output));
  if (got.kind === "ran" && !got.output && !requests.length) out.append(make("p", "찍은 것이 없습니다."));
  if (got.why) item("is-bad", got.exit ? `종료 코드 ${got.exit}` : "멈췄습니다", got.why);
  for (const t of got.tests ?? []) item(t.pass ? "is-ok" : "is-bad", `시험 ${t.name} ${t.pass ? "통과" : "실패"}`, ...(t.pass ? [] : [`기대한 값: ${t.expect}`, make("code", `나온 값: ${t.actual ?? "없음"}`)]));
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
  if (r.times) return `${r.times}건이 한꺼번에 왔습니다. ${["ok", "no", "stop"].map((k) => [k, outcomes(r).filter((x) => x === k).length]).filter(([, n]) => n).map(([k, n]) => `${n}건 ${{ ok: "통과", no: "거절", stop: "처리 못 함" }[k]}`).join(", ")}.`;
  let error = "";
  try { error = JSON.parse(r.answer)?.error ?? ""; } catch { /* an answer need not be JSON */ }
  const bin = binOf(r.status);
  if (error === "the server could not finish this") return "이 요청을 처리하다 멈췄습니다. 서버는 계속 돕니다.";
  return bin === "ok" ? "통과했습니다." : `${bin === "no" ? "거절했습니다" : "처리하지 못했습니다"}${typeof error === "string" && error ? `: ${error}` : "."}`;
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
    if (mine === newest) { land(bin); $("#said").textContent = says(r); }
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
  const [card, parts] = await Promise.all([fetch("card.naya").then((r) => r.text()), fetch("examples.json").then((r) => r.json())]);
  programs = { card: [{ name: "card.naya", text: card }], ...Object.fromEntries(parts.flatMap((p) => p.items.map((e) => [e.key, e.files]))) };
  $("#pick").append(...parts.map((p) => {
    const g = Object.assign(document.createElement("optgroup"), { label: p.ko });
    g.append(...p.items.map((e) => new Option(e.ko, e.key)));
    return g;
  }));
  open("card");
  ways();
})();
