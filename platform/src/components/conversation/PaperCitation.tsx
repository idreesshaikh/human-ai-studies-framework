import type { Grounding } from "@/lib/types";
import { paperSourceHref, publicPaperReference } from "@/lib/paperReference";

export function PaperCitation({ g }: { g: Grounding }) {
  const href = paperSourceHref({ paperRef: g.ref });
  const reference = publicPaperReference(g.ref);
  const publication = [g.venue, g.year].filter(Boolean).join(", ");

  return (
    <div className="min-w-0 type-caption [overflow-wrap:anywhere]">
      {href ? (
        <a className="text-accent underline underline-offset-2" href={href} target="_blank" rel="noreferrer">
          {g.title}
        </a>
      ) : <p className="text-text">{g.title}</p>}
      {publication && <p className="text-text-muted">{publication}</p>}
      {(g.why || reference || g.confidence != null) && (
        <details className="mt-1">
          <summary className="cursor-pointer text-text-muted">Paper details</summary>
          {g.why && <p className="mt-2 whitespace-pre-wrap text-text">{g.why}</p>}
          {reference && <p className="mt-1 text-text-muted">{reference}</p>}
          {g.confidence != null && (
            <p className="mt-1 text-text-muted">Source quality score {g.confidence.toFixed(2)} (recency, citations and venue).</p>
          )}
        </details>
      )}
    </div>
  );
}
