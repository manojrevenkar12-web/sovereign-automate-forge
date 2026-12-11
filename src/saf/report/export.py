"""Write the dashboard's data file from results/. The dashboard never computes a number itself."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from saf.report.readme import LABEL, LEAD, NOTE, ORDER


def export(root: Path) -> None:
    res = root / "results"
    split = "heldout" if (res / "heldout.json").exists() else "dev"
    r = json.loads((res / f"{split}.json").read_text())
    cl = json.loads((res / f"claims-{split}.json").read_text()) if (res / f"claims-{split}.json").exists() else {"claims": [], "held": 0, "total": 0}
    world = yaml.safe_load((root / "configs/world.yml").read_text())
    W = r["weeks_by_design"]
    data = {
        "split": split,
        "weeks": r["weeks"],
        "requestsPerWeek": r["requests_per_week"],
        "lead": LEAD,
        "drift": world["drift"][split],
        "designs": [{"id": k, "label": LABEL[k], "note": NOTE.get(k, ""), **{kk: v for kk, v in r["designs"][k].items()}} for k in ORDER],
        "weekly": [{"week": int(wk), **{k: {"gpu_s": W[k][wk]["gpu_s"], "correct": W[k][wk]["correct"], "workflow": W[k][wk]["workflow"]} for k in (LEAD, "platform_no_compiler", "react_70b")}}
                   for wk in sorted(W[LEAD], key=int)],
        "families": [{"family": f, **v} for f, v in r["families"][LEAD].items()],
        "workflows": r["workflows"].get(LEAD, []),
        "workflowLog": r["workflow_log"].get(LEAD, []),
        "examples": r["examples"],
        "claims": cl["claims"],
        "held": cl["held"],
        "total": cl["total"],
        "derived": r["derived"],
    }
    out = root / "dashboard/public/data/results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str) + "\n")
