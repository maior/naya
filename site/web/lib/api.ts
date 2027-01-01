import type { Doc, Shelf } from "./docs.ts";

export type File = { name: string; text: string };
export type Example = {
  key: string; title: string; ko: string; says: string; command: string;
  output: string; exit: number; why: string; files: File[]; checked_clock: boolean;
};
export type Part = { id: string; title: string; ko: string; items: Example[] };
export type Mistake = { file: string; line: number; col: number; message: string; help: string };
export type Asked = { method: string; target: string; body: string; status: number | null; answer: string | null; times?: number; from?: string; in?: string };
export type Sent = { request: string; answer: string };
export type Test = { name: string; expect: string; actual: string | null; pass: boolean };
export type Result =
  | { kind: "ran"; output: string; cut: boolean; exit: number; why: string; rust: string; tests: Test[]; requests: Asked[]; asked: Sent[] }
  | { kind: "refused"; errors: Mistake[] }
  | { kind: "external"; rust: string }
  | { kind: "stopped"; why: string; output: string; rust: string };

/** For the server side of Next. null when the API does not answer. */
async function told<T>(path: string): Promise<T | null> {
  try {
    const r = await fetch(`${process.env.NAYA_API ?? "http://127.0.0.1:9037"}/api/${path}`, { cache: "no-store" });
    return r.ok ? await r.json() : null;
  } catch {
    return null;
  }
}
export const parts = () => told<Part[]>("examples");
export const shelves = () => told<Shelf[]>("documents");
export const document = (id: string) => told<Doc & { text?: string }>(`documents/${encodeURIComponent(id)}`);

export async function run(files: File[], signal: AbortSignal): Promise<Result> {
  const r = await fetch("/api/run", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ files }), signal });
  const got = await r.json().catch(() => null);
  if (r.ok && got) return got;
  const detail = typeof got?.detail === "string" ? got.detail : r.status === 422 ? "프로그램이 너무 길거나 파일 이름이 맞지 않습니다." : null;
  throw new Error(detail ?? "실행하는 서버(9037)가 답하지 않습니다. 켜져 있는지 확인해 주세요.");
}
