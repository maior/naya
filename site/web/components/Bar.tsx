import Link from "next/link";

// eslint-disable-next-line @next/next/no-html-link-for-pages -- a file, not a page of Next
const Try = () => <a href="/try/index.html">브라우저에서 써 보기</a>;

export function Bar() {
  return (
    <header className="bar">
      <nav className="wide" aria-label="사이트"><Link href="/">예제로 배우는 Naya</Link><Link href="/docs">개발 문서</Link><Try /></nav>
    </header>
  );
}
