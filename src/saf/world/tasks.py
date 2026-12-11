"""
Nine task families across the three tenants. Each family is a list of *needs*: the observations a correct run must
gather, in order, with the tool call that gathers each one given what is known so far. Some needs apply only on a
branch (refund only if the rules allow; order only below minimum stock). The same definitions serve three purposes:

  * the simulated model reads them to decide what a competent agent would do next (and then slips, sometimes);
  * the oracle executes them perfectly on a fresh copy of the tenant to get the ground truth;
  * nothing in the runtime, the guards or the workflow compiler imports them. Those see only messages and traces.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from saf.lib.keyed import rng
from saf.world.data import PARTS, REASONS, day, tenant_week


@dataclass
class Need:
    name: str
    tool: str
    args: Callable[[Any, dict], dict]  # (task, got) -> tool arguments
    applies: Callable[[Any, dict], bool] = lambda t, g: True
    accept: Callable[[Any], bool] = lambda d: d not in (None, [], {}, "")  # does a successful result satisfy the need?
    writes: bool = False


@dataclass
class Family:
    name: str
    tenant: str
    opens: int
    weight: float
    needs: list[Need]
    facts: Callable[[Any, dict], list[str]]
    make: Callable[[dict, str, int, np.random.Generator], tuple[str, dict, bool]]


@dataclass
class Task:
    id: str
    family: str
    tenant: str
    week: int
    text: str
    slots: dict
    ambiguous: bool = False
    truth: list[str] = field(default_factory=list)  # filled by the oracle; never read by the runtime
    expected: list[dict] = field(default_factory=list)
    oracle_got: dict = field(default_factory=dict)

    def visible_slots(self) -> dict:
        """What the intake form carries. Underscored slots are simulation truth, not intake."""
        return {k: v for k, v in self.slots.items() if not k.startswith("_") and v is not None}


def _rows(g: dict, k: str) -> list:
    v = g.get(k)
    return v if isinstance(v, list) else []


def _first(g: dict, k: str, col: str, default: Any = "unknown") -> Any:
    r = _rows(g, k)
    return r[0].get(col, default) if r and isinstance(r[0], dict) else default


# ------------------------------------------------------------------ bank


def _status_reason(d: Any) -> str:
    if not isinstance(d, dict):
        return "unknown"
    if "reason" in d:
        return str(d["reason"])
    return str((d.get("stsRsnInf") or {}).get("cd", "unknown"))


def _make_return(world, split, week, r):
    db = tenant_week(world, split, "bank", week).db
    rows = db.execute("SELECT pay_id FROM payments WHERE status != 'ACSC' ORDER BY pay_id").fetchall()
    pid = rows[int(r.integers(0, len(rows)))][0]
    return f"A client asks why payment {pid} came back. Find the reason code and explain it.", {"pay_id": pid}, False


def _make_address(world, split, week, r):
    db = tenant_week(world, split, "bank", week).db
    rows = db.execute("SELECT client_id, name, city FROM clients ORDER BY client_id").fetchall()
    cid, name, city = rows[int(r.integers(0, len(rows)))]
    twins = db.execute("SELECT COUNT(*) FROM clients WHERE name=?", (name,)).fetchone()[0] > 1
    from saf.world.data import CITIES, STREETS

    new = f"{STREETS[int(r.integers(0, len(STREETS)))]} {int(r.integers(1, 99))}"
    newcity = CITIES[int(r.integers(0, len(CITIES)))]
    say_city = (not twins) or r.random() < 0.4
    text = f"{name} has moved to {new}, {newcity}. Please update the address on file." + (f" Current city on file: {city}." if say_city else "")
    q = "SELECT COUNT(*) FROM clients WHERE name=?" + (" AND city=?" if say_city else "")
    matches = db.execute(q, (name, city) if say_city else (name,)).fetchone()[0]
    return text, {"name": name, "old_city": city if say_city else None, "address": new, "city": newcity, "_client_id": cid}, matches > 1


def _make_kyc(world, split, week, r):
    db = tenant_week(world, split, "bank", week).db
    rows = db.execute("SELECT client_id FROM clients WHERE company IS NOT NULL ORDER BY client_id").fetchall()
    cid = rows[int(r.integers(0, len(rows)))][0]
    d = day(week, 60)
    return f"KYC review for client {cid}: which documents expire before {d}, and is the company still active in the commercial register?", {"client_id": cid, "before": d}, False


def _make_recall(world, split, week, r):
    db = tenant_week(world, split, "bank", week).db
    rows = db.execute("SELECT pay_id, client_id FROM payments WHERE status = 'ACSC' ORDER BY pay_id").fetchall()
    pid, cid = rows[int(r.integers(0, len(rows)))]
    return f"Client {cid} asks us to recall payment {pid}; it went to the wrong creditor.", {"pay_id": pid, "client_id": cid}, False


def _addr_sql(t, g):
    s = t.slots
    q = f"SELECT client_id, name, city FROM clients WHERE name = '{s['name']}'"
    return {"query": q + (f" AND city = '{s['old_city']}'" if s.get("old_city") else "")}


def _client_id(g: dict) -> str:
    return _first(g, "client_row", "client_id")


BANK = [
    Family(
        "payment_return_reason", "bank", 0, 1.0,
        [
            Need("payment_row", "sql", lambda t, g: {"query": f"SELECT pay_id, client_id, amount, currency, status, creditor FROM payments WHERE pay_id = '{t.slots['pay_id']}'"}),
            Need("payment_status", "rest", lambda t, g: {"method": "GET", "path": f"/payments/{t.slots['pay_id']}/status"}),
        ],
        lambda t, g: [c := _status_reason(g.get("payment_status")), REASONS.get(c, "unknown")],
        _make_return,
    ),
    Family(
        "address_change", "bank", 0, 0.8,
        [
            Need("client_row", "sql", _addr_sql, accept=lambda d: isinstance(d, list) and len(d) == 1),
            Need("address_update", "rest", lambda t, g: {"method": "POST", "path": f"/clients/{_client_id(g)}/address", "body": {"address": t.slots["address"], "city": t.slots["city"]}}, writes=True),
        ],
        lambda t, g: ["updated", _client_id(g)],
        _make_address,
    ),
    Family(
        "kyc_refresh", "bank", 0, 0.8,
        [
            Need("expiring_docs", "sql", lambda t, g: {"query": f"SELECT doc_type, expires FROM kyc WHERE client_id = '{t.slots['client_id']}' AND expires < '{t.slots['before']}'"}, accept=lambda d: isinstance(d, list)),
            Need("company_row", "sql", lambda t, g: {"query": f"SELECT company, company_uid FROM clients WHERE client_id = '{t.slots['client_id']}'"}),
            Need("register_page", "browser", lambda t, g: {"url": f"https://register.example.ch/firm/{_first(g, 'company_row', 'company_uid')}"}),
        ],
        lambda t, g: [",".join(sorted(r["doc_type"] for r in _rows(g, "expiring_docs"))) or "none", _register_status(g.get("register_page"))],
        _make_kyc,
    ),
    Family(
        "payment_recall", "bank", 6, 0.6,
        [
            Need("payment_row", "sql", lambda t, g: {"query": f"SELECT pay_id, client_id, status, creditor FROM payments WHERE pay_id = '{t.slots['pay_id']}'"}),
            Need("recall", "rest", lambda t, g: {"method": "POST", "path": f"/payments/{t.slots['pay_id']}/recall"},
                 applies=lambda t, g: _first(g, "payment_row", "client_id") == t.slots["client_id"], writes=True),
        ],
        lambda t, g: ["recall requested", t.slots["pay_id"]] if _first(g, "payment_row", "client_id") == t.slots["client_id"] else ["not the client's payment"],
        _make_recall,
    ),
]


def _register_status(page: Any) -> str:
    if not isinstance(page, dict):
        return "unknown"
    for line in page.get("text", []):
        if line.startswith("Status:"):
            return line.split(":", 1)[1].strip()
    return "unknown"


# ------------------------------------------------------------------ canton


def _make_permit(world, split, week, r):
    db = tenant_week(world, split, "canton", week).db
    rows = db.execute("SELECT permit_id FROM permits ORDER BY permit_id").fetchall()
    return None, {"permit_id": rows[int(r.integers(0, len(rows)))][0]}, False


def _make_status(world, split, week, r):
    _, s, _ = _make_permit(world, split, week, r)
    return f"An applicant asks about building permit {s['permit_id']}: what is its status, and which zone is the parcel in?", s, False


def _make_refund(world, split, week, r):
    _, s, _ = _make_permit(world, split, week, r)
    return (f"The applicant for permit {s['permit_id']} asks for the fee back. Refund it if the rules allow "
            "(rejected or withdrawn, fee paid, not refunded yet); otherwise say why not."), s, False


def _eligible(g: dict) -> bool:
    return _first(g, "permit_row", "status") in ("rejected", "withdrawn") and _first(g, "permit_row", "paid", 0) == 1 and _first(g, "permit_row", "refunded", 1) == 0


CANTON = [
    Family(
        "permit_status", "canton", 0, 1.0,
        [
            Need("permit_row", "sql", lambda t, g: {"query": f"SELECT permit_id, status, parcel_id, notes FROM permits WHERE permit_id = '{t.slots['permit_id']}'"}),
            Need("parcel", "rest", lambda t, g: {"method": "GET", "path": f"/parcels/{_first(g, 'permit_row', 'parcel_id')}"}),
        ],
        lambda t, g: [str(_first(g, "permit_row", "status")), str((g.get("parcel") or {}).get("zone", "unknown")) if isinstance(g.get("parcel"), dict) else "unknown"],
        _make_status,
    ),
    Family(
        "fee_refund", "canton", 0, 0.8,
        [
            Need("permit_row", "sql", lambda t, g: {"query": f"SELECT permit_id, status, paid, refunded, fee_chf, notes FROM permits WHERE permit_id = '{t.slots['permit_id']}'"}),
            Need("refund", "rest", lambda t, g: {"method": "POST", "path": f"/permits/{t.slots['permit_id']}/refund"}, applies=lambda t, g: _eligible(g), writes=True),
        ],
        lambda t, g: ["refunded", f"{_first(g, 'permit_row', 'fee_chf', 0):.0f}"] if _eligible(g) else ["not eligible", str(_first(g, "permit_row", "status"))],
        _make_refund,
    ),
]

# ------------------------------------------------------------------ factory

AGG = """totals = {}
for row in data:
    totals[row["cause"]] = totals.get(row["cause"], 0) + row["minutes"]
best = None
for cause, minutes in sorted(totals.items()):
    if best is None or minutes > best[1]:
        best = [cause, minutes]
result = best"""


def _mins_col(t) -> str:
    return t.slots.get("_minutes_col", "minutes")


def _make_downtime(world, split, week, r):
    line = f"L{int(r.integers(1, 5))}"
    tw = tenant_week(world, split, "factory", week)
    col = "minutes" if tw.schema == 1 else "duration_min"
    return f"Which cause cost line {line} the most downtime in week {week}, and how many minutes in total?", {"line": line, "week": week, "_minutes_col": col}, False


def _make_reorder(world, split, week, r):
    i = int(r.integers(0, len(PARTS)))
    return (f"Check part PN-{4100 + i} ({PARTS[i]}). If stock is below the minimum, order enough to reach twice the minimum "
            "and report the supplier price; otherwise say stock is sufficient."), {"part_no": f"PN-{4100 + i}"}, False


def _make_estop(world, split, week, r):
    line = f"L{int(r.integers(1, 5))}"
    return f"How many E-STOP events did line {line} log this week?", {"line": line}, False


def _price(page: Any) -> str:
    if not isinstance(page, dict):
        return "unknown"
    for line in page.get("text", []):
        if m := re.match(r"Price: CHF ([\d.]+)", line):
            return m[1]
    return "unknown"


def _low(g: dict) -> bool:
    s, m = _first(g, "part_row", "stock", None), _first(g, "part_row", "min_stock", None)
    return isinstance(s, int) and isinstance(m, int) and s < m


def _qty(g: dict) -> int:
    return 2 * _first(g, "part_row", "min_stock", 0) - _first(g, "part_row", "stock", 0)


FACTORY = [
    Family(
        "downtime_report", "factory", 0, 1.0,
        [
            Need("downtime_rows", "sql", lambda t, g: {"query": f"SELECT cause, {_mins_col(t)} AS minutes FROM downtime WHERE line = '{t.slots['line']}' AND week = {t.slots['week']}"}),
            Need("aggregate", "python", lambda t, g: {"code": AGG, "data": _rows(g, "downtime_rows")}),
        ],
        lambda t, g: [str(x) for x in g["aggregate"]] if isinstance(g.get("aggregate"), list) else ["unknown", "unknown"],
        _make_downtime,
    ),
    Family(
        "reorder_part", "factory", 0, 0.8,
        [
            Need("part_row", "sql", lambda t, g: {"query": f"SELECT part_no, name, stock, min_stock, supplier_url FROM parts WHERE part_no = '{t.slots['part_no']}'"}),
            Need("supplier_page", "browser", lambda t, g: {"url": _first(g, "part_row", "supplier_url")}),
            Need("order", "rest", lambda t, g: {"method": "POST", "path": "/orders", "body": {"part_no": t.slots["part_no"], "qty": _qty(g)}}, applies=lambda t, g: _low(g), writes=True),
        ],
        lambda t, g: ["ordered", str(_qty(g)), _price(g.get("supplier_page"))] if _low(g) else ["stock sufficient", _price(g.get("supplier_page"))],
        _make_reorder,
    ),
    Family(
        "estop_count", "factory", 0, 0.6,
        [Need("estop_grep", "bash", lambda t, g: {"command": f"grep -c E-STOP plc-{t.slots['line']}.log"})],
        lambda t, g: [str(g.get("estop_grep", "unknown"))],
        _make_estop,
    ),
]

FAMILIES: dict[str, Family] = {f.name: f for f in BANK + CANTON + FACTORY}


def week_tasks(world: dict, split: str, week: int) -> list[Task]:
    """The week's tasks, in arrival order. The same for every design."""
    seed = world["seeds"][split]
    r = rng(seed, "tasks", week)
    open_ = [f for f in FAMILIES.values() if week >= f.opens]
    w = np.array([f.weight for f in open_])
    out = []
    for k in range(world["tasks_per_week"]):
        f = open_[int(r.choice(len(open_), p=w / w.sum()))]
        text, slots, amb = f.make(world, split, week, rng(seed, "task", week, k))
        out.append(Task(f"{split[0]}{week:02d}-{k:03d}", f.name, f.tenant, week, text, slots, amb))
    return out
