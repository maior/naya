import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Bar } from "@/components/Bar";
import { NoApi } from "@/components/NoApi";
import { Reading } from "@/components/Reading";
import { document, shelves } from "@/lib/api";
import { headings } from "@/lib/docs";

type Props = { params: Promise<{ name: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { name } = await params;
  const d = (await shelves())?.flatMap((s) => s.items).find((x) => x.id === name);
  return d ? { title: d.title, description: d.says } : {};
}

export default async function Document({ params }: Props) {
  const { name } = await params;
  const list = await shelves();
  if (!list) return <NoApi />;
  if (!list.some((s) => s.items.some((d) => d.id === name))) notFound();
  const doc = await document(name);
  if (!doc) return <NoApi />;
  if (doc.kind === "page")
    return (
      <div className="drawn">
        <Bar />
        <iframe src={`/api/documents/${doc.id}/page`} title={doc.title} sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox" />
      </div>
    );
  const parts = headings(doc.text!);
  const contents = (
    <ul className="contents">
      {list.map((s) => (
        <li key={s.title}>
          <details open={s.items.some((d) => d.id === name)}>
            <summary>{s.title}</summary>
            <ul>
              {s.items.map((d) => (
                <li key={d.id}>
                  <Link href={`/docs/${d.id}`} aria-current={d.id === name ? "page" : undefined}>{d.title}</Link>
                  {d.id === name && parts.length > 1 && <ul className="parts">{parts.map((h) => <li key={h.id}><a href={`#${h.id}`}>{h.text}</a></li>)}</ul>}
                </li>
              ))}
            </ul>
          </details>
        </li>
      ))}
    </ul>
  );
  return (
    <>
      <Bar />
      <div className="wide lesson">
        <nav aria-label="문서 차례" className="side">{contents}</nav>
        <main>
          <details className="menu"><summary>문서 차례</summary><nav aria-label="문서 차례">{contents}</nav></details>
          <p className="topic">{doc.path}</p>
          <Reading doc={doc} text={doc.text!} shelves={list} />
        </main>
      </div>
    </>
  );
}
