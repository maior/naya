export type Piece = { text: string; kind: "" | "comment" | "text" | "word" | "number" };

const NAYA =
  /(\/\/[^\n]*)|("(?:\\.|[^"\\\n])*")|\b(fn|let|var|if|else|for|in|until|while|return|struct|enum|match|throw|throws|catch|import|extern|uses|reads(?= only\b)|(?<=\breads )only|checked(?= by\b)|(?<=\bchecked )by|pages(?= +from\b)|(?<=\bpages )from|(?<=\} )plain|break|continue|serve|true|false|none|pub|as|mut|use|impl|mod|loop|const|static|trait|where|move|ref|self|crate|super)\b|\b(\d+(?:\.\d+)?)\b/g;
const KINDS = ["comment", "text", "word", "number"] as const;

/** The text in pieces that are coloured alike; together they are the text again. */
export function pieces(text: string): Piece[] {
  const out: Piece[] = [];
  let at = 0;
  for (const m of text.matchAll(NAYA)) {
    if (m.index > at) out.push({ text: text.slice(at, m.index), kind: "" });
    out.push({ text: m[0], kind: KINDS[m.slice(1).findIndex((g) => g !== undefined)] });
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push({ text: text.slice(at), kind: "" });
  return out;
}

/** How many spaces before the cursor go when a closing brace is typed on an empty line. */
export function outdentBefore(before: string): number {
  const line = before.slice(before.lastIndexOf("\n") + 1);
  return line && !line.trim() ? Math.min(4, line.length) : 0;
}

/** What Enter starts the next line with: the indent of this one, one more after an opening brace. */
export function indentAfter(before: string): string {
  const line = before.slice(before.lastIndexOf("\n") + 1);
  const indent = /^ */.exec(line)![0];
  return line.trimEnd().endsWith("{") ? indent + "    " : indent;
}
