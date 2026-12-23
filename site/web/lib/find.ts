import type { Example, Part } from "./api.ts";

/** The topics with the examples in which every word is found, in names, sentences or code. */
export function found(parts: Part[], asked: string): Part[] {
  const words = asked.toLowerCase().split(/\s+/).filter(Boolean);
  const holds = (p: Part, e: Example) => {
    const text = [p.ko, p.title, e.key, e.ko, e.title, e.says, ...e.files.map((f) => f.text)].join("\n").toLowerCase();
    return words.every((w) => text.includes(w));
  };
  return parts.map((p) => ({ ...p, items: p.items.filter((e) => holds(p, e)) })).filter((p) => p.items.length > 0);
}
