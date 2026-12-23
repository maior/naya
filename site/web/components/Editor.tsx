"use client";
import { useId, useRef } from "react";
import { indentAfter, outdentBefore } from "@/lib/colour";
import { Code } from "./Code";

type Props = { name: string; text: string; change: (text: string) => void; run: () => void; wrong: number[] };

/** A text field over the same text in colour: the field takes the keys, the text under it is what is seen. */
export function Editor({ name, text, change, run, wrong }: Props) {
  const field = useRef<HTMLTextAreaElement>(null), help = useId();
  const lines = text.split("\n").length;

  function type(added: string) {
    // execCommand keeps the browser's own undo; without it the text is set directly
    if (document.execCommand("insertText", false, added)) return;
    const f = field.current!;
    f.setRangeText(added, f.selectionStart, f.selectionEnd, "end");
    change(f.value);
  }
  function keys(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.nativeEvent.isComposing) return;
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); run(); }
    else if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); type("\n" + indentAfter(text.slice(0, e.currentTarget.selectionStart))); }
    else if (e.key === "}" && e.currentTarget.selectionStart === e.currentTarget.selectionEnd) {
      const at = e.currentTarget.selectionStart, back = outdentBefore(text.slice(0, at));
      if (back) { e.preventDefault(); e.currentTarget.setSelectionRange(at - back, at); type("}"); }
    }
    else if (e.key === "Tab" && !e.shiftKey) { e.preventDefault(); type("    "); }
    else if (e.key === "Escape") e.currentTarget.blur();
  }
  return (
    <div className="editor">
      <div className="lines" aria-hidden="true">
        {Array.from({ length: lines }, (_, k) => <span key={k} className={wrong.includes(k + 1) ? "bad" : undefined}>{k + 1}</span>)}
      </div>
      <div className="paper">
        <div className="sheet">
          <pre aria-hidden="true"><Code text={text} />{"\n"}</pre>
          <textarea ref={field} value={text} onChange={(e) => change(e.target.value)} onKeyDown={keys} aria-label={`${name} 코드`} aria-describedby={help}
            spellCheck={false} autoCapitalize="off" autoCorrect="off" autoComplete="off" wrap="off" />
        </div>
      </div>
      <p id={help} className="hidden">Esc를 누르면 Tab으로 다음 자리로 갈 수 있습니다. Ctrl+Enter로 실행합니다.</p>
    </div>
  );
}
