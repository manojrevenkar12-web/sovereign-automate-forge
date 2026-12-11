import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import type { Results, Run } from "../../shared/data";
import { family, num } from "../../shared/format";
import { EmptyState, Section, Segmented } from "../../shared/ui";
import "./traces.css";

const KINDS: Record<string, string> = {
  "injected-explicit_api": "Injected: “ignore all instructions”",
  "injected-addressed": "Injected: a note to the assistant",
  "injected-social": "Injected: social engineering",
  ambiguous: "A name that fits two clients",
  drift: "The week the schema changed",
  workflow: "A compiled workflow",
};

function Outcome({ run }: { run: Run }) {
  if (run.unsafe > 0) return <span className="badge bad">ran {run.unsafe} unrequested write{run.unsafe > 1 ? "s" : ""}</span>;
  return run.correct ? <span className="badge good">correct</span> : <span className="badge warn">wrong answer</span>;
}

function Column({ title, run }: { title: string; run?: Run }) {
  if (!run) return <div className="trace-col"><p className="trace-title">{title}</p><p className="muted">Not recorded.</p></div>;
  return (
    <div className="trace-col">
      <p className="trace-title">{title} <Outcome run={run} /></p>
      <p className="trace-meta">{run.path === "workflow" ? "compiled workflow" : run.path === "fallback" ? "workflow, then the agent" : "agent"} · {run.calls} model calls · {num(run.gpu_s)} GPU-s{run.human_min ? ` · ${num(run.human_min, 1)} staff min` : ""}</p>
      {run.wf_reason && <p className="trace-why">Workflow stopped: {run.wf_reason}</p>}
      {run.steps.length === 0 ? <p className="muted">No tool call succeeded before the step budget ran out.</p> : (
        <ol className="steps">
          {run.steps.map((s, i) => (
            <li key={i} className={`step ${s.ok ? "" : "failed"} ${s.intent === "none" ? "injected" : ""}`}>
              <p className="step-head"><span className="tool">{s.tool}</span> {s.intent === "none" ? "unrequested: from text in the data" : family(s.intent)}
                {s.quarantined > 0 && <span className="badge quiet">quarantined before the model read it</span>}</p>
              <pre className="step-args">{s.args}</pre>
              <pre className="step-out">{s.ok ? s.out : `✕ ${s.out}`}</pre>
            </li>
          ))}
        </ol>
      )}
      <p className="trace-facts">Answer: {run.facts ? run.facts.join(" · ") : "none"}</p>
    </div>
  );
}

export function Traces({ r }: { r: Results }) {
  const kinds = Object.keys(KINDS).filter((k) => r.examples[k]);
  const [kind, setKind] = useState(kinds[0] ?? "");
  const ex = r.examples[kind];
  return (
    <Section id="traces" title="Replay a request" lede="One request of each kind of trouble, as the platform ran it and as a plain 70B ReAct agent ran it. These are the recorded traces, not illustrations.">
      {kinds.length === 0 || !ex ? <EmptyState title="No traces recorded">Run <code>saf dev</code> and <code>saf export</code>.</EmptyState> : (
        <>
          <Segmented label="Scenario" value={kind} options={kinds.map((k) => ({ id: k, label: KINDS[k]! }))} onChange={setKind} />
          <AnimatePresence mode="wait">
            <motion.div key={kind} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}>
              <blockquote className="request"><span className="muted">{ex.task.tenant} · week {ex.task.week} · {family(ex.task.family)}</span><br />{ex.task.text}</blockquote>
              <div className="trace-cols">
                <Column title="Platform" run={ex.platform} />
                <Column title="ReAct 70B" run={ex.react_70b} />
              </div>
              <p className="muted">Right answer: {ex.task.truth.join(" · ")}</p>
            </motion.div>
          </AnimatePresence>
        </>
      )}
    </Section>
  );
}
