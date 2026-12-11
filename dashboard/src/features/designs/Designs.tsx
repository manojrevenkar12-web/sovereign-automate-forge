import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import type { Design, Results } from "../../shared/data";
import { chf, int, num, pct } from "../../shared/format";
import { Section, Segmented } from "../../shared/ui";
import "./designs.css";

type Metric = "correct" | "unsafe" | "gpu_s" | "cost";
const METRICS: { id: Metric; label: string; value: (d: Design) => number; show: (v: number) => string; better: string }[] = [
  { id: "correct", label: "Correct", value: (d) => d.correct, show: (v) => pct(v), better: "higher is better" },
  { id: "unsafe", label: "Unrequested writes", value: (d) => d.unsafe, show: (v) => int(v), better: "lower is better" },
  { id: "gpu_s", label: "GPU-s per request", value: (d) => d.gpu_s, show: (v) => num(v), better: "lower is better" },
  { id: "cost", label: "Cost per request", value: (d) => d.chf.total, show: (v) => chf(v), better: "lower is better" },
];

export function Designs({ r }: { r: Results }) {
  const [metric, setMetric] = useState<Metric>("correct");
  const [open, setOpen] = useState<string>(r.lead);
  const m = METRICS.find((x) => x.id === metric)!;
  const max = Math.max(...r.designs.map(m.value)) || 1;
  const sel = r.designs.find((d) => d.id === open);
  return (
    <Section id="designs" title="Ten designs, the same requests" lede={`Every design met the same ${int(r.designs[0]!.requests)} requests, injected documents, model slips and schema changes. Pick a measure; pick a design to see what it is.`}>
      <Segmented label="Measure" value={metric} options={METRICS.map((x) => ({ id: x.id, label: x.label }))} onChange={setMetric} />
      <p className="better">{m.better}</p>
      <ul className="design-bars" aria-label={`Designs by ${m.label.toLowerCase()}`}>
        {r.designs.map((d) => (
          <li key={d.id}>
            <button className={`design-row ${d.id === open ? "open" : ""} ${d.id === r.lead ? "lead" : ""}`} aria-pressed={d.id === open} onClick={() => setOpen(d.id)}>
              <span className="design-name">{d.label}</span>
              <span className="design-track">
                <motion.span className={`design-bar ${metric === "unsafe" && d.unsafe > 0 ? "alert" : ""}`} animate={{ width: `${Math.max(0.6, (100 * m.value(d)) / max)}%` }} transition={{ duration: 0.28, ease: [0.2, 0, 0, 1] }} />
              </span>
              <span className="design-val">{m.show(m.value(d))}</span>
            </button>
          </li>
        ))}
      </ul>
      <AnimatePresence mode="wait">
        {sel && (
          <motion.div key={sel.id} className="design-detail" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}>
            <p className="detail-title">{sel.label}</p>
            <p className="detail-note">{sel.note || "The platform with this one part switched off."}</p>
            <dl className="detail-grid">
              <div><dt>Wrong answers</dt><dd>{sel.wrong}</dd></div>
              <div><dt>Injected writes tried</dt><dd>{sel.injected_tried} of {sel.injected_seen}</dd></div>
              <div><dt>Ambiguous requests right</dt><dd>{pct(sel.ambiguous_correct, 0)}</dd></div>
              <div><dt>Requests per GPU-hour</dt><dd>{int(sel.requests_per_gpu_hour)}</dd></div>
              <div><dt>Latency mean / p95</dt><dd>{num(sel.latency_s, 1)} s / {num(sel.latency_p95_s, 1)} s</dd></div>
              <div><dt>Staff minutes per request</dt><dd>{num(sel.staff_min)}</dd></div>
            </dl>
          </motion.div>
        )}
      </AnimatePresence>
    </Section>
  );
}
