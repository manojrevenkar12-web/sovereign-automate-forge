import type { Results } from "../../shared/data";
import { Section } from "../../shared/ui";
import "./claims.css";

export function Claims({ r }: { r: Results }) {
  const limits = r.claims.filter((c) => c.id.startsWith("limit_"));
  const gains = r.claims.filter((c) => !c.id.startsWith("limit_"));
  return (
    <Section id="claims" title={`${r.held} of ${r.total} pre-registered claims hold`} lede={r.split === "heldout" ? "Written and locked before the held-out weeks were run, once. A claim that failed would be listed here as failed, not rewritten." : "Dev results: the held-out weeks have not been run yet."}>
      <div className="claim-cols">
        <ul className="claims" aria-label="What the platform does better">
          {gains.map((c) => <li key={c.id} className={c.holds ? "held" : "failed"}><span className="mark" aria-label={c.holds ? "holds" : "fails"}>{c.holds ? "✓" : "✕"}</span>{c.text}</li>)}
        </ul>
        <ul className="claims limits" aria-label="Where it is not better">
          {limits.map((c) => <li key={c.id} className={c.holds ? "held" : "failed"}><span className="mark" aria-label={c.holds ? "holds" : "fails"}>{c.holds ? "✓" : "✕"}</span>{c.text.replace(/^Limit: /, "")}</li>)}
        </ul>
      </div>
    </Section>
  );
}
