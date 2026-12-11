import { useState } from "react";
import { type Results, weekOf } from "../../shared/data";
import { num, pct } from "../../shared/format";
import { Section } from "../../shared/ui";
import "./weeks.css";

const W = 760, H = 260, X0 = 48, X1 = W - 24, Y0 = 20, Y1 = H - 36;
const SERIES = [
  { id: "platform", label: "Platform", cls: "s-lead" },
  { id: "platform_no_compiler", label: "Without the compiler", cls: "s-base" },
  { id: "react_70b", label: "ReAct 70B", cls: "s-ref" },
];

export function Weeks({ r }: { r: Results }) {
  const [hover, setHover] = useState<number | null>(null);
  const rows = r.weekly;
  const top = Math.max(...rows.flatMap((w) => SERIES.map((s) => weekOf(w, s.id).gpu_s))) * 1.15;
  const x = (i: number) => X0 + ((X1 - X0) * i) / Math.max(1, rows.length - 1);
  const y = (v: number) => Y1 - ((Y1 - Y0) * v) / top;
  const h = hover === null ? null : rows[hover];
  return (
    <Section id="weeks" title="Week by week" lede="GPU-seconds per request. The platform starts as an agent and hands kinds of requests to workflows as they prove themselves; a schema change knocks one back for a week.">
      <div className="weeks-card">
        <ul className="legend" aria-label="Series">
          {SERIES.map((s) => <li key={s.id}><span className={`swatch ${s.cls}`} />{s.label}</li>)}
          <li><span className="swatch s-drift" />Schema change</li>
        </ul>
        <svg viewBox={`0 0 ${W} ${H}`} className="weeks-svg" role="img" aria-label="GPU-seconds per request by week for three designs" onMouseLeave={() => setHover(null)}>
          {[0, top / 2, top].map((t) => (
            <g key={t}><line x1={X0} x2={X1} y1={y(t)} y2={y(t)} className="grid" /><text x={X0 - 8} y={y(t) + 4} className="tick" textAnchor="end">{num(t, 1)}</text></g>
          ))}
          {Object.entries(r.drift).map(([tenant, wk]) => (
            <g key={tenant}><line x1={x(wk)} x2={x(wk)} y1={Y0} y2={Y1} className="drift" /><text x={x(wk) + 4} y={Y0 + 10} className="drift-label">{tenant}</text></g>
          ))}
          {SERIES.map((s) => (
            <polyline key={s.id} className={`line ${s.cls}`} points={rows.map((w, i) => `${x(i)},${y(weekOf(w, s.id).gpu_s)}`).join(" ")} />
          ))}
          {rows.map((w, i) => <text key={w.week} x={x(i)} y={Y1 + 18} className="tick" textAnchor="middle">{w.week}</text>)}
          {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={Y0} y2={Y1} className="cross" />}
          {rows.map((w, i) => (
            <rect key={w.week} x={x(i) - (X1 - X0) / rows.length / 2} y={Y0} width={(X1 - X0) / rows.length} height={Y1 - Y0} className="hit"
              onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} tabIndex={0} aria-label={`Week ${w.week}`} />
          ))}
        </svg>
        <p className="readout" aria-live="polite">
          {h ? (
            <>Week {h.week}: platform {num(weekOf(h, "platform").gpu_s)} GPU-s per request ({pct(weekOf(h, "platform").workflow, 0)} as workflows,
              {" "}{pct(weekOf(h, "platform").correct)} correct); without the compiler {num(weekOf(h, "platform_no_compiler").gpu_s)}; ReAct 70B {num(weekOf(h, "react_70b").gpu_s)}.</>
          ) : <>Point at a week to read it.</>}
        </p>
      </div>
    </Section>
  );
}
