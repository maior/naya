import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Bar } from "@/components/Bar";
import { NoApi } from "@/components/NoApi";
import { Workbench } from "@/components/Workbench";
import { parts } from "@/lib/api";

type Props = { params: Promise<{ part: string; name: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { part, name } = await params;
  const e = (await parts())?.flatMap((p) => p.items).find((x) => x.key === `${part}/${name}`);
  return e ? { title: e.ko, description: e.says } : {};
}

export default async function Page({ params }: Props) {
  const { part, name } = await params;
  const list = await parts();
  if (!list) return <NoApi />;
  const all = list.flatMap((p) => p.items);
  const at = all.findIndex((x) => x.key === `${part}/${name}`);
  if (at < 0) notFound();
  const e = all[at], before = all[at - 1], after = all[at + 1];
  const topic = list.find((p) => p.id === part)!;
  const contents = (
    <ul className="contents">
      {list.map((p) => (
        <li key={p.id}>
          <details open={p.id === part}>
            <summary>{p.ko}</summary>
            <ul>
              {p.items.map((x) => (
                <li key={x.key}><Link href={`/${x.key}`} aria-current={x.key === e.key ? "page" : undefined}>{x.ko}</Link></li>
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
        <nav aria-label="차례" className="side">{contents}</nav>
        <main>
          <details className="menu"><summary>차례</summary><nav aria-label="차례">{contents}</nav></details>
          <p className="topic">{topic.ko}</p>
          <h1>{e.ko}</h1>
          <p className="says">{e.says}</p>
          <Workbench key={e.key} files={e.files} known={{ output: e.output, exit: e.exit, why: e.why, command: e.command, clock: e.checked_clock }} />
          <nav aria-label="앞뒤 예제" className="turn">
            {before ? <Link href={`/${before.key}`}><span>이전</span>{before.ko}</Link> : <i />}
            {after ? <Link href={`/${after.key}`} className="next"><span>다음</span>{after.ko}</Link> : <i />}
          </nav>
        </main>
      </div>
    </>
  );
}
