import type { Metadata } from "next";
import Link from "next/link";
import { Bar } from "@/components/Bar";
import { NoApi } from "@/components/NoApi";
import { shelves } from "@/lib/api";

export const metadata: Metadata = { title: "개발 문서", description: "Naya의 사용법, 설계, 로드맵과 작업 기록" };

export default async function Docs() {
  const list = await shelves();
  if (!list) return <NoApi />;
  return (
    <>
      <Bar />
      <main className="wide shelves">
        <h1>개발 문서</h1>
        <p className="says">저장소에 있는 글을 지금 그대로 보여 줍니다. 파일을 고치면 여기서도 바뀝니다.</p>
        <div className="topics">
          {list.map((s) => (
            <section key={s.title}>
              <h2>{s.title}</h2>
              <ul>{s.items.map((d) => <li key={d.id}><Link href={`/docs/${d.id}`}><b>{d.title}</b><span lang={d.id === "usage-en" ? "en" : undefined}>{d.says}</span></Link></li>)}</ul>
            </section>
          ))}
        </div>
      </main>
    </>
  );
}
