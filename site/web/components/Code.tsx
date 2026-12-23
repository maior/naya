import { Fragment, memo } from "react";
import { pieces } from "@/lib/colour";

export const Code = memo(function Code({ text }: { text: string }) {
  return pieces(text).map((p, k) => (p.kind ? <span key={k} className={`c-${p.kind}`}>{p.text}</span> : <Fragment key={k}>{p.text}</Fragment>));
});
