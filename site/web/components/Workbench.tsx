"use client";
import { useEffect, useRef, useState } from "react";
import { type File, type Result, run } from "@/lib/api";
import { Code } from "./Code";
import { Editor } from "./Editor";

type Known = { output: string; exit: number; why: string; command: string; clock: boolean };
type Props = { files: File[]; known?: Known; small?: boolean };

/** Code that can be changed and run, and what came of it. */
export function Workbench({ files: given, known, small = false }: Props) {
  const [files, setFiles] = useState(given);
  const [at, open] = useState(0);
  const [result, setResult] = useState<Result | null>(null);
  const [failure, fail] = useState("");
  const [busy, setBusy] = useState(false);
  const [side, show] = useState<"output" | "rust">("output");
  const [copied, setCopied] = useState("");
  const going = useRef<AbortController | null>(null);
  useEffect(() => () => going.current?.abort(), []);

  const external = files.some((f) => f.name.endsWith(".rs"));
  const changed = files.some((f, k) => f.text !== given[k].text);

  async function start() {
    going.current?.abort();
    const mine = (going.current = new AbortController());
    setBusy(true);
    fail("");
    try {
      const got = await run(files, mine.signal);
      setResult(got);
      if (got.kind === "external") show("rust");
      if (got.kind === "refused") {
        show("output");
        const k = files.findIndex((f) => f.name === got.errors[0].file);
        if (k >= 0) open(k);
      }
    } catch (e) {
      if (mine.signal.aborted) return;
      setResult(null);
      fail(e instanceof Error ? e.message : String(e));
    }
    if (!mine.signal.aborted) setBusy(false);
  }
  function edit(text: string) {
    setFiles((fs) => fs.map((f, k) => (k === at ? { ...f, text } : f)));
    setResult((r) => (r?.kind === "refused" ? null : r));
  }
  function reset() {
    going.current?.abort();
    setBusy(false);
    setFiles(given);
    setResult(null);
    fail("");
    show("output");
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(files[at].text);
      setCopied("복사했습니다");
    } catch {
      setCopied("복사하지 못했습니다");
    }
    setTimeout(() => setCopied(""), 1600);
  }

  const wrong = result?.kind === "refused" ? result.errors.filter((e) => e.file === files[at].name).map((e) => e.line) : [];
  const rust = result && "rust" in result ? result.rust : "";
  return (
    <div className={small ? "bench small" : "bench"}>
      <section className="code" aria-label="코드">
        <div className="tools">
          <div className="files">
            {files.map((f, k) => <button key={f.name} type="button" aria-pressed={k === at} onClick={() => open(k)}>{f.name.split("/").pop()}</button>)}
          </div>
          {!small && <button type="button" className="quiet" onClick={copy}>{copied || "복사"}</button>}
          {changed && <button type="button" className="quiet" onClick={reset}>처음 코드로</button>}
          <button type="button" className="go" onClick={start} aria-busy={busy}>{busy ? "실행 중" : external ? "Rust 보기" : "실행"}</button>
        </div>
        <Editor name={files[at].name} text={files[at].text} change={edit} run={start} wrong={wrong} />
      </section>
      <section className="result" aria-label="결과" aria-live="polite">
        <div className="tools">
          <button type="button" aria-pressed={side === "output"} onClick={() => show("output")}>결과</button>
          <button type="button" aria-pressed={side === "rust"} onClick={() => show("rust")}>만들어진 Rust</button>
        </div>
        <div className="shown">
          {side === "rust" ? (
            rust ? <pre><Code text={rust} /></pre> : <p>실행하면 이 코드가 어떤 Rust가 되는지 여기에 보입니다.</p>
          ) : failure ? <p className="bad">{failure}</p> : <Output result={result} known={known} external={external} changed={changed} />}
        </div>
      </section>
    </div>
  );
}

function Output({ result, known, external, changed }: { result: Result | null; known?: Known; external: boolean; changed: boolean }) {
  if (!result || result.kind === "external") {
    if (!known) return <p>실행을 누르면 결과가 여기에 나옵니다.</p>;
    return (
      <>
        <p className="cmd">$ {known.command}</p>
        <pre>{known.output}</pre>
        <End exit={known.exit} why={known.why} />
        {external && <p>옆에 둔 Rust 파일을 쓰는 예제라 여기서는 실행하지 않습니다. {changed ? "위는 처음 코드의 결과입니다. " : ""}컴퓨터에 Naya를 설치하면 위 명령으로 실행할 수 있습니다.</p>}
        {known.clock && <p>검사할 때의 시계로 돌린 결과입니다. 컴퓨터에서 실행하면 실제 시각이 나옵니다.</p>}
      </>
    );
  }
  if (result.kind === "refused")
    return (
      <ul className="mistakes">
        {result.errors.map((e, k) => <li key={k}><b>{e.file} {e.line}번째 줄</b>{e.message}{e.help && <span>{e.help}</span>}</li>)}
      </ul>
    );
  if (result.kind === "stopped") return <>{result.output && <pre>{result.output}</pre>}<p className="bad">{result.why}</p></>;
  return (
    <>
      {result.requests.length > 0 && (
        <ol className="requests">
          {result.requests.map((r, k) => (
            <li key={k}>
              <p><b>{r.method}</b> {r.target}{r.body && <code>{r.body}</code>}{r.times && <span> {r.times}건을 한꺼번에</span>}{r.from && <span> {r.from} 화면에서</span>}{r.in && <span> {r.in} 언어로</span>}</p>
              {r.times ? <p><code>{r.answer}</code></p> : <p className={r.status !== null && r.status < 400 ? "good" : "bad"}><b>{r.status}</b> <code>{r.answer}</code></p>}
            </li>
          ))}
        </ol>
      )}
      {result.requests.length > 0 ? <Rest output={result.output} requests={result.requests} /> : <pre>{result.output || "(찍은 것이 없습니다)"}</pre>}
      {result.asked.length > 0 && (
        <>
          <p className="cmd">다른 서버에 보낸 것과 준비해 둔 답</p>
          <ol className="requests">
            {result.asked.map((s, k) => (
              <li key={k}><pre>{s.request.trimEnd()}</pre><p className={/^[23]/.test(s.answer) ? "good" : "bad"}><code>{s.answer}</code></p></li>
            ))}
          </ol>
        </>
      )}
      {result.cut && <p>결과가 길어서 앞부분만 보입니다.</p>}
      <End exit={result.exit} why={result.why} />
      {result.tests.length > 0 && (
        <ul className="tests">
          {result.tests.map((t) => (
            <li key={t.name} className={t.pass ? "good" : "bad"}>
              <b>시험 {t.name} {t.pass ? "통과" : "실패"}</b>{!t.pass && <span>기대한 값: {t.expect}<br />나온 값: {t.actual ?? "(없음)"}</span>}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

/** What a server printed besides its answers, which are shown with their requests. */
function Rest({ output, requests }: { output: string; requests: { status: number | null; answer: string | null }[] }) {
  const answers = requests.map((r) => `${r.status === null ? "" : `${r.status} `}${r.answer}`.replaceAll("\n", "\\n").replaceAll("\r", "\\r"));
  const lines = output.replace(/\n$/, "").split("\n").filter((ln) => (ln === answers[0] ? (answers.shift(), false) : true));
  return lines.length ? <><p className="cmd">화면에 찍은 것</p><pre>{lines.join("\n")}</pre></> : null;
}

function End({ exit, why }: { exit: number; why: string }) {
  return exit ? <p className="bad">종료 코드 {exit}: {why}</p> : null;
}
