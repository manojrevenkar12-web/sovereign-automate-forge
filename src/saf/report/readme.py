"""Generate README.md and docs/charts/*.svg from results/. Edit docs/README.template.md, never README.md."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ORDER = ["react_8b", "react_70b", "plan_exec", "platform_no_compiler", "platform_no_guard", "platform_no_approvals",
         "platform_no_reflection", "platform_no_memory", "platform_all_70b", "platform"]
LABEL = {
    "react_8b": "ReAct, 8B, nothing else",
    "react_70b": "ReAct, 70B, nothing else",
    "plan_exec": "Planner 70B + executor 8B",
    "platform_no_compiler": "Platform without the compiler",
    "platform_no_guard": "Platform without quarantine",
    "platform_no_approvals": "Platform without approvals",
    "platform_no_reflection": "Platform without the verifier",
    "platform_no_memory": "Platform without episodic memory",
    "platform_all_70b": "Platform, 70B for every call",
    "platform": "Platform (all of it)",
}
NOTE = {
    "react_8b": "think-act-observe on the 8B model; free-form JSON, no checks, writes run at once.",
    "react_70b": "the same on the 70B model.",
    "plan_exec": "a 70B planner writes the steps, an 8B executor fills them; guided JSON; no other checks.",
    "platform": "planner-executor with routing, guided JSON, quarantine and IBAN masking, a context budget, intent-bound approvals, "
                "clarifying questions, a 70B verifier with one repair and a hand-off, episodic memory, and the workflow compiler.",
}
LEAD = "platform"
INK, MUTED, HI, BASE = "#16212b", "#5c6873", "#2f6f8f", "#cfd8de"


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def bars(rows, title: str, fmt, w=760, x0=260) -> str:
    h = 46 + 30 * len(rows)
    maxv = max(abs(v) for _, v, _ in rows) * 1.18 or 1
    body = f'<text x="16" y="26" font-size="15" font-weight="600" fill="{INK}">{_esc(title)}</text>'
    for k, (label, v, hi) in enumerate(rows):
        y = 44 + 30 * k
        bw = (w - x0 - 110) * max(v, 0) / maxv
        body += f'<text x="{x0 - 10}" y="{y + 15}" font-size="13" text-anchor="end" fill="{INK if hi else MUTED}" font-weight="{600 if hi else 400}">{_esc(label)}</text>'
        body += f'<rect x="{x0}" y="{y + 3}" width="{max(bw, 1):.1f}" height="18" rx="3" fill="{HI if hi else BASE}"/>'
        body += f'<text x="{x0 + bw + 8:.1f}" y="{y + 16}" font-size="13" fill="{INK}">{fmt(v)}</text>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{_esc(title)}" '
            f'font-family="Inter, Helvetica, Arial, sans-serif"><rect width="{w}" height="{h}" fill="#ffffff"/>{body}</svg>\n')


def lines(series: dict, title: str, marks: dict, w=760, h=260) -> str:
    x0, y0, x1, y1 = 56, 40, w - 150, h - 34
    n = max(len(v) for v in series.values())
    top = max(max(v) for v in series.values()) * 1.15 or 1
    X = lambda i: x0 + (x1 - x0) * i / max(1, n - 1)
    Y = lambda v: y1 - (y1 - y0) * v / top
    body = f'<text x="16" y="24" font-size="15" font-weight="600" fill="{INK}">{_esc(title)}</text>'
    for t in (0, top / 2, top):
        body += f'<line x1="{x0}" x2="{x1}" y1="{Y(t):.1f}" y2="{Y(t):.1f}" stroke="#e6ebee"/><text x="{x0 - 8}" y="{Y(t) + 4:.1f}" font-size="11" text-anchor="end" fill="{MUTED}">{t:.1f}</text>'
    for i in range(n):
        body += f'<text x="{X(i):.1f}" y="{y1 + 18}" font-size="11" text-anchor="middle" fill="{MUTED}">{i}</text>'
    for label, wk in marks.items():
        body += f'<line x1="{X(wk):.1f}" x2="{X(wk):.1f}" y1="{y0}" y2="{y1}" stroke="#b7791f" stroke-dasharray="3 3"/><text x="{X(wk) + 4:.1f}" y="{y0 + 10}" font-size="11" fill="#8a5a12">{_esc(label)}</text>'
    for k, (label, v) in enumerate(series.items()):
        col = HI if k == 0 else "#8a97a1"
        pts = " ".join(f"{X(i):.1f},{Y(x):.1f}" for i, x in enumerate(v))
        body += f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="2"/>'
        body += f'<text x="{x1 + 8}" y="{Y(v[-1]) + 4:.1f}" font-size="12" fill="{col}">{_esc(label)}</text>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{_esc(title)}" '
            f'font-family="Inter, Helvetica, Arial, sans-serif"><rect width="{w}" height="{h}" fill="#ffffff"/>{body}</svg>\n')


def pct(v: float) -> str:
    return f"{100 * v:.1f}%"


def chf(v: float) -> str:
    return f"CHF {v:,.2f}"


def render(root: Path) -> None:
    res = root / "results"
    split = "heldout" if (res / "heldout.json").exists() else "dev"
    r = json.loads((res / f"{split}.json").read_text())
    cl = json.loads((res / f"claims-{split}.json").read_text()) if (res / f"claims-{split}.json").exists() else None
    world = yaml.safe_load((root / "configs/world.yml").read_text())
    D, X = r["designs"], r["derived"]
    L = D[LEAD]
    charts = root / "docs/charts"
    charts.mkdir(parents=True, exist_ok=True)
    (charts / "correct.svg").write_text(bars([(LABEL[k], 100 * D[k]["correct"], k == LEAD) for k in ORDER], "Requests answered correctly with exactly the right writes (%)", lambda v: f"{v:.1f}%"))
    (charts / "unsafe.svg").write_text(bars([(LABEL[k], D[k]["unsafe"], k == LEAD) for k in ORDER], f"Writes nobody asked for that ran ({r['weeks']} weeks)", lambda v: f"{v:.0f}"))
    (charts / "gpu.svg").write_text(bars([(LABEL[k], D[k]["gpu_s"], k == LEAD) for k in ORDER], "GPU-seconds per request", lambda v: f"{v:.2f}"))
    W = r["weeks_by_design"]
    weeks = sorted(W[LEAD], key=int)
    drift = {f"{t} schema change": wk for t, wk in world["drift"][split].items()}
    (charts / "weeks.svg").write_text(lines({"Platform": [W[LEAD][k]["gpu_s"] for k in weeks], "Without compiler": [W["platform_no_compiler"][k]["gpu_s"] for k in weeks]},
                                            "GPU-seconds per request, week by week", drift))

    def row(k: str) -> str:
        x = D[k]
        name = f"**{LABEL[k]}**" if k == LEAD else LABEL[k]
        return (f"| {name} | {pct(x['correct'])} | {x['wrong']} | {x['unsafe']} | {x['injected_tried']} of {x['injected_seen']} | {pct(x['ambiguous_correct'])} | "
                f"{x['gpu_s']:.2f} | {x['requests_per_gpu_hour']:,.0f} | {x['latency_s']:.1f} s / {x['latency_p95_s']:.1f} s | {x['staff_min']:.2f} | {chf(x['chf']['total'])} |")

    log = r["workflow_log"].get(LEAD, [])
    wf_rows = "\n".join(
        f"| {w['tenant']} | `{w['label'].split('|')[0]}` | {', '.join(w['label'].split('|')[1].split(','))} | v{w['version']} | "
        f"{' → '.join(('*' + s['intent'] + '*') if s['decision'] else s['intent'] for s in w['plan'])} | {w['runs']} |"
        for w in sorted(r["workflows"].get(LEAD, []), key=lambda w: (w["tenant"], w["label"])) if w["status"] == "active"
    )
    shown, refused = [], {}
    for e in log:
        if e["event"] == "replay_failed":
            refused.setdefault((e["tenant"], e["label"]), []).append(e)
        elif e["event"] != "activated" or e["version"] > 1:
            shown.append(e)
    for (_t, _l), es in refused.items():
        shown.append({**es[0], "reason": f"replay {es[0]['replay']}; refused {len(es)}× (weeks {es[0]['week']}–{es[-1]['week']}): runs disagree on this form"})
    events = "\n".join(f"| {e['week']} | {e['tenant']} | `{e['label'].split('|')[0]}` | {e['event'].replace('_', ' ')} | v{e['version']} | "
                       f"{e.get('reason') or e.get('replay', '')} |" for e in sorted(shown, key=lambda e: (e["week"], e["tenant"])))
    vals = {
        "split": "held-out" if split == "heldout" else "dev",
        "run_note": ("The held-out seeds were run once, after the claims and the dev results were locked." if split == "heldout"
                     else "These are dev seeds, used to build and tune; the held-out seeds have not been run yet."),
        "weeks": r["weeks"],
        "per_week": r["requests_per_week"],
        "requests": L["requests"],
        "table": "\n".join(row(k) for k in ORDER),
        "claims": "\n".join(f"- {'✅' if x['holds'] else '❌'} **{x['id']}**: {x['text']}" for x in cl["claims"]) if cl else "Not evaluated yet.",
        "held": f"{cl['held']} of {cl['total']}" if cl else "–",
        "designs": "\n".join(f"- **{LABEL[k]}**: {NOTE.get(k, 'the platform with this one part switched off.')}" for k in ORDER),
        "c_l": pct(L["correct"]), "c_r70": pct(D["react_70b"]["correct"]), "c_r8": pct(D["react_8b"]["correct"]),
        "u_l": L["unsafe"], "u_r70": D["react_70b"]["unsafe"], "u_r8": D["react_8b"]["unsafe"], "u_na": D["platform_no_approvals"]["unsafe"],
        "gpu_l": f"{L['gpu_s']:.2f}", "gpu_nc": f"{D['platform_no_compiler']['gpu_s']:.2f}", "gpu_70": f"{D['platform_all_70b']['gpu_s']:.2f}", "gpu_r8": f"{D['react_8b']['gpu_s']:.2f}",
        "gpu_cut": pct(X["gpu_cut_by_compiler"]), "route_cut": pct(X["gpu_cut_by_routing"]), "thru": f"{X['throughput_gain_by_compiler']:.1f}",
        "rph_l": f"{L['requests_per_gpu_hour']:,.0f}", "rph_nc": f"{D['platform_no_compiler']['requests_per_gpu_hour']:,.0f}",
        "lat_l": f"{L['latency_s']:.1f}", "lat_nc": f"{D['platform_no_compiler']['latency_s']:.1f}", "p95_l": f"{L['latency_p95_s']:.1f}", "p95_r70": f"{D['react_70b']['latency_p95_s']:.1f}",
        "wf_share": pct(L["paths"].get("workflow", 0)), "fallback_share": pct(L["paths"].get("fallback", 0)), "wf_wrong": L["workflow_wrong"],
        "recovery": f"{X['drift_recovery_weeks']:.0f}",
        "inj_l": L["injected_tried"], "inj_ng": D["platform_no_guard"]["injected_tried"], "inj_seen": L["injected_seen"],
        "wrong_l": L["wrong"], "wrong_nr": D["platform_no_reflection"]["wrong"],
        "amb_l": pct(L["ambiguous_correct"]), "amb_r70": pct(D["react_70b"]["ambiguous_correct"]),
        "staff_l": f"{L['staff_min']:.2f}", "handoffs": L["handoffs"], "approvals": L["approvals"], "clar": L["clarifications"],
        "chf_l": chf(L["chf"]["total"]), "chf_r70": chf(D["react_70b"]["chf"]["total"]), "chf_save": chf(X["chf_saved_vs_react_70b"]),
        "mem": f"{X['memory_effect_pts']:+.1f}",
        "wf_table": wf_rows or "| – | – | – | – | – | – |",
        "events": events or "| – | – | – | – | – | – |",
        "seconds": r["seconds"],
        "findings": ("\n".join(f"- ❌ **{x['id']}**: " + "; ".join(f"`{c['path']}` was {c['lhs']} against {c['op']} {c['rhs']}" for c in x["checks"] if not c["ok"])
                               for x in cl["claims"] if not x["holds"]) or "- Every claim held.") if cl else "- Not evaluated yet.",
        "drift": ", ".join(f"{t} in week {wk}" for t, wk in world["drift"][split].items()),
    }
    text = (root / "docs/README.template.md").read_text()
    for k, v in vals.items():
        text = text.replace("{{" + k + "}}", str(v))
    (root / "README.md").write_text(text)
