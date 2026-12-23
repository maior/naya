import Link from "next/link";

export default function NotFound() {
  return <main className="wide alone"><h1>그런 주소가 없습니다</h1><p><Link href="/">예제 목록</Link>이나 <Link href="/docs">개발 문서</Link>에서 찾아 보세요.</p></main>;
}
