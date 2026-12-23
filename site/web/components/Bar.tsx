import Link from "next/link";

export function Bar() {
  return (
    <header className="bar">
      <nav className="wide" aria-label="사이트"><Link href="/">예제로 배우는 Naya</Link><Link href="/docs">개발 문서</Link></nav>
    </header>
  );
}
