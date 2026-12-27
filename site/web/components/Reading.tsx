import Link from "next/link";
import Markdown, { type Components } from "react-markdown";
import rehypeSlug from "rehype-slug";
import remarkGfm from "remark-gfm";
import { type Doc, type Shelf, whither } from "@/lib/docs";
import { Code } from "./Code";

/** A Markdown document of the repository. HTML inside it is left out, not run. */
export function Reading({ doc, text, shelves }: { doc: Doc; text: string; shelves: Shelf[] }) {
  const parts: Components = {
    a({ href = "", children }) {
      const to = whither(decodeURI(href), doc.path, shelves);
      if ("path" in to) return <span title={to.path}>{children}</span>;
      return to.outside ? <a href={to.href} rel="noreferrer">{children}</a> : <Link href={to.href}>{children}</Link>;
    },
    // eslint-disable-next-line @next/next/no-img-element -- it comes from the repository as it is now
    img: ({ src, alt }) => <img src={`/api/documents/pictures/${String(src).split("/").pop()}`} alt={alt ?? ""} loading="lazy" style={{ maxWidth: "100%", height: "auto" }} />,
    code({ className, children }) {
      const text = String(children);
      return <code className={className}>{/language-(naya|rust)/.test(className ?? "") ? <Code text={text} /> : text}</code>;
    },
    pre: ({ children }) => <pre tabIndex={0}>{children}</pre>,
    table: ({ children }) => <div className="table" tabIndex={0} role="region" aria-label="표"><table>{children}</table></div>,
  };
  return <article className="reading" lang={doc.lang}><Markdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeSlug]} components={parts} skipHtml>{text}</Markdown></article>;
}
