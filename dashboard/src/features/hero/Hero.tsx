import { motion, useReducedMotion } from "motion/react";
import type { Results } from "../../shared/data";
import { int, num, pct } from "../../shared/format";
import "./hero.css";

/* The one orchestrated moment: an agent run (every block a model call, width = GPU-seconds) collapses into the same
   request as a compiled workflow. */
function Strip({ label, gpu, calls, latency, width, tone, delay, from }: {
  label: string; gpu: number; calls: number; latency: number; width: number; tone: "agent" | "workflow"; delay: number; from?: number;
}) {
  const still = useReducedMotion();
  const n = Math.max(1, Math.round(calls));
  return (
    <div className="strip-row">
      <div className="strip-meta">
        <span className="strip-label">{label}</span>
        <span className="strip-nums">{num(calls, 1)} model calls · {num(gpu, 2)} GPU-s · {num(latency, 1)} s</span>
      </div>
      <div className="strip-track">
        <motion.div
          className={`strip strip-${tone}`}
          initial={still ? false : { width: `${from ?? width}%` }}
          animate={{ width: `${width}%` }}
          transition={{ duration: 1.1, delay, ease: [0.2, 0, 0, 1] }}
          role="img"
          aria-label={`${label}: ${num(gpu, 2)} GPU-seconds over ${num(calls, 1)} model calls`}
        >
          {Array.from({ length: n }, (_, i) => <span key={i} className="cell" />)}
        </motion.div>
      </div>
    </div>
  );
}

export function Hero({ r }: { r: Results }) {
  const lead = r.designs.find((d) => d.id === r.lead)!;
  const base = r.designs.find((d) => d.id === "platform_no_compiler")!;
  const r70 = r.designs.find((d) => d.id === "react_70b")!;
  const agent = base.by_path.agent!;
  const wf = lead.by_path.workflow;
  const max = agent.gpu_s;
  return (
    <header className="hero">
      <p className="kicker">sovereign-automate-forge · {r.split === "heldout" ? "held-out weeks, run once" : "dev weeks"}</p>
      <h1>Agents that turn into workflows once they have proved themselves.</h1>
      <p className="hero-lede">
        On Swiss-hosted open-weight models, {pct(lead.paths.workflow ?? 0, 0)} of {int(lead.requests)} requests ran as compiled
        workflows. That is <strong>{num(r.derived.throughput_gain_by_compiler, 1)}× the requests per GPU-hour</strong>, {pct(lead.correct)} answered
        correctly, and {lead.unsafe} unrequested write{lead.unsafe === 1 ? "" : "s"} against {r70.unsafe} for a plain 70B agent.
      </p>
      {wf ? (
        <div className="strips" aria-label="The same kind of request, as an agent run and as a compiled workflow">
          <Strip label="As an agent" gpu={agent.gpu_s} calls={agent.calls} latency={agent.latency_s} width={100} tone="agent" delay={0} />
          <Strip label="Once compiled" gpu={wf.gpu_s} calls={wf.calls} latency={wf.latency_s} width={(100 * wf.gpu_s) / max} tone="workflow" delay={0.5} from={100} />
        </div>
      ) : (
        <p className="hero-lede">No workflow has been compiled in these results yet.</p>
      )}
    </header>
  );
}
