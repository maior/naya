import Link from "next/link";
import { NoApi } from "@/components/NoApi";
import { Topics } from "@/components/Topics";
import { Workbench } from "@/components/Workbench";
import { parts } from "@/lib/api";

const FIRST = `struct Fruit(name: String, count: Int)

fn main() {
    let basket = [Fruit("fig", 3), Fruit("pear", 5)]
    for f in basket {
        print("\${f.name}: \${f.count}")
    }
    print("all: \${basket.sumOf { it.count }}")
}
`;

export default async function Home() {
  const list = await parts();
  if (!list) return <NoApi />;
  const count = list.reduce((n, p) => n + p.items.length, 0);
  return (
    <>
      <header className="top">
        <div className="wide first">
          <div>
            <h1>예제로 배우는 Naya</h1>
            <p>짧은 프로그램 {count}개를 읽고, 고치고, 바로 실행해 보세요. 설치할 것은 없습니다.</p>
            {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- a file, not a page of Next */}
            <p><a href="/try/index.html">서버를 브라우저 안에서 돌려 보기</a> · <Link href="/docs">개발 문서 보기</Link></p>
            <p>Naya는 읽기 쉬운 코드를 Rust로 바꾸는 언어입니다. 아래 예제든 이 코드든 고쳐서 실행하면 어떤 Rust가 되는지도 볼 수 있습니다.</p>
          </div>
          <Workbench files={[{ name: "main.naya", text: FIRST }]} small />
        </div>
      </header>
      <main className="wide">
        <Topics parts={list} />
      </main>
    </>
  );
}
