"use client";
import Link from "next/link";
import { useState } from "react";
import type { Part } from "@/lib/api";
import { found } from "@/lib/find";

export function Topics({ parts }: { parts: Part[] }) {
  const [asked, ask] = useState("");
  const shown = found(parts, asked);
  return (
    <>
      <search className="find">
        <input type="search" value={asked} onChange={(e) => ask(e.target.value)} placeholder="예제 찾기: 정렬, fromJson, 파일" aria-label="예제 찾기" />
      </search>
      <p role="status" className="hidden">{asked ? `${shown.reduce((n, p) => n + p.items.length, 0)}개를 찾았습니다` : ""}</p>
      {shown.length === 0 && <p className="none">맞는 예제가 없습니다. 다른 낱말로 찾아 보세요.</p>}
      <div className="topics">
        {shown.map((p) => (
          <section key={p.id} id={p.id}>
            <h2>{p.ko}</h2>
            <ul>
              {p.items.map((e) => (
                <li key={e.key}><Link href={`/${e.key}`}><b>{e.ko}</b><span>{e.says}</span></Link></li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </>
  );
}
