import type { Results } from "../../shared/data";
import { family } from "../../shared/format";
import { EmptyState, Section } from "../../shared/ui";
import "./workflows.css";

const TENANT: Record<string, string> = { bank: "Private bank", canton: "Cantonal building office", factory: "Machine factory" };

export function Workflows({ r }: { r: Results }) {
  const active = r.workflows.filter((w) => w.status === "active");
  const events = r.workflowLog.filter((e) => e.event === "demoted" || (e.event === "activated" && e.version > 1));
  const refused = Array.from(new Set(r.workflowLog.filter((e) => e.event === "replay_failed").map((e) => `${e.tenant}|${e.label}`)));
  return (
    <Section id="workflows" title="What the compiler learned" lede="Each workflow was learned from accepted runs, replayed on the requests it came from, and only then switched on. Blue steps run as code; amber steps are decisions the model still makes.">
      {active.length === 0 ? (
        <EmptyState title="No workflows yet">The compiler needs at least six accepted runs that agree before it compiles a task type.</EmptyState>
      ) : (
        <div className="wf-grid">
          {Object.keys(TENANT).map((t) => (
            <div key={t} className="wf-col">
              <h3>{TENANT[t]}</h3>
              {active.filter((w) => w.tenant === t).map((w) => (
                <article key={w.label} className="wf-card">
                  <p className="wf-name">{family(w.label.split("|")[0]!)} <span className="wf-ver">v{w.version}</span></p>
                  <ol className="wf-steps" aria-label={`Steps of ${family(w.label.split("|")[0]!)}`}>
                    {w.plan.map((s) => <li key={s.intent} className={s.decision ? "decision" : "code"} title={s.decision ? "the model decides this step" : "runs as code"}>{s.tool} · {family(s.intent)}</li>)}
                  </ol>
                  <p className="wf-meta">{w.runs} runs · learned from {w.support}</p>
                </article>
              ))}
            </div>
          ))}
        </div>
      )}
      {(events.length > 0 || refused.length > 0) && (
        <ul className="wf-events" aria-label="Workflow events">
          {events.map((e, i) => (
            <li key={i} className={e.event}><span className="ev-week">week {e.week}</span>{family(e.label.split("|")[0]!)} v{e.version} {e.event === "demoted" ? `demoted: ${e.reason}` : "back after replay " + e.replay}</li>
          ))}
          {refused.map((k) => {
            const [t, l] = k.split("|");
            return <li key={k} className="refused"><span className="ev-week">{t}</span>{family(l!)} with form {k.split("|").slice(2).join(", ") || "fields"}: refused, the runs never agree (a person is needed every time)</li>;
          })}
        </ul>
      )}
    </Section>
  );
}
