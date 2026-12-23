import GithubSlugger from "github-slugger";

export type Doc = { id: string; path: string; title: string; says: string; kind: "text" | "page"; lang: "ko" | "en" };
export type Shelf = { title: string; items: Doc[] };

/** Where a link of the document FROM leads on this site. A file that is not shown here has no address, only a path. */
export function whither(link: string, from: string, shelves: Shelf[]): { href: string; outside?: true } | { path: string } {
  if (link.startsWith("#")) return { href: link };
  if (/^https?:\/\//.test(link)) return { href: link, outside: true };
  if (/^[a-z][a-z0-9+.-]*:/i.test(link)) return { path: link };
  const [file, part] = link.split("#");
  const steps: string[] = [];
  for (const s of [...from.split("/").slice(0, -1), ...file.split("/")]) {
    if (s === "..") steps.pop();
    else if (s && s !== ".") steps.push(s);
  }
  const path = steps.join("/");
  if (/^docs\/examples\.(md|html)$/.test(path)) return { href: "/" };
  const doc = shelves.flatMap((s) => s.items).find((d) => d.path === path);
  return doc ? { href: `/docs/${doc.id}${part ? `#${part}` : ""}` } : { path };
}

/** The headings of the second level, with the ids that rehype-slug gives them. */
export function headings(text: string): { id: string; text: string }[] {
  const slugs = new GithubSlugger(), out = [];
  let fence = "";
  for (const line of text.split("\n")) {
    const mark = /^ {0,3}(`{3,}|~{3,})/.exec(line)?.[1];
    if (mark) fence = !fence ? mark : mark.startsWith(fence) ? "" : fence;
    const head = !fence && /^(#{1,6}) +(.+?)(?: +#+)?$/.exec(line);
    if (!head) continue;
    const says = head[2].replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/[`*]/g, "");
    const id = slugs.slug(says); // every heading takes its id, also those that are not listed
    if (head[1] === "##") out.push({ id, text: says });
  }
  return out;
}
