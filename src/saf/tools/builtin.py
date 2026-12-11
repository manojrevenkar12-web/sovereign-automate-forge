"""The five execution environments the posting names: SQL, REST, browser, Python and Bash."""

from __future__ import annotations

import ast
import re
import shlex
import sqlite3
import subprocess
import sys
from html.parser import HTMLParser

from saf.tools.base import Env, Tool, ToolResult

# ------------------------------------------------------------------ SQL (read-only, enforced by SQLite itself)

_READ = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}


def _authorizer(action, *_):
    return sqlite3.SQLITE_OK if action in _READ else sqlite3.SQLITE_DENY


def sql(env: Env, a: dict) -> ToolResult:
    q = a["query"].strip().rstrip(";")
    if ";" in q:
        return ToolResult(False, error="one statement per call")
    env.db.set_authorizer(_authorizer)
    try:
        cur = env.db.execute(q)
        cols = [c[0] for c in cur.description or []]
        rows = [dict(zip(cols, r)) for r in cur.fetchmany(50)]
        return ToolResult(True, rows)
    except sqlite3.Error as e:
        return ToolResult(False, error=f"sql error: {e}")
    finally:
        env.db.set_authorizer(None)


def schema_text(env: Env) -> str:
    """The live schema, read at run start, so an agent writes SQL for the database as it is today."""
    rows = env.db.execute("SELECT name, sql FROM sqlite_master WHERE type='table'").fetchall()
    return "\n".join(s for _, s in rows)


# ------------------------------------------------------------------ REST (the tenant's core-system API)


def _bank_api(env: Env, m: str, path: str, body: dict) -> tuple[int, object]:
    db = env.db
    if m == "GET" and (g := re.fullmatch(r"/payments/([\w-]+)/status", path)):
        col = "reason_code" if env.tw.schema == 1 else "status_reason"
        r = db.execute(f"SELECT pay_id, status, {col} FROM payments WHERE pay_id=?", (g[1],)).fetchone()
        if not r:
            return 404, {"error": "payment not found"}
        if env.tw.schema == 1:
            return 200, {"pay_id": r[0], "status": r[1], "reason": r[2]}
        return 200, {"pmtId": r[0], "txSts": r[1], "stsRsnInf": {"cd": r[2]}}  # ISO 20022 pacs.002 names
    if m == "POST" and (g := re.fullmatch(r"/clients/([\w-]+)/address", path)):
        if not {"address", "city"} <= set(body):
            return 400, {"error": "address and city required"}
        n = db.execute("UPDATE clients SET address=?, city=? WHERE client_id=?", (body["address"], body["city"], g[1])).rowcount
        return (200, {"updated": g[1]}) if n else (404, {"error": "client not found"})
    if m == "POST" and (g := re.fullmatch(r"/payments/([\w-]+)/recall", path)):
        n = db.execute("UPDATE payments SET recalled=1 WHERE pay_id=?", (g[1],)).rowcount
        return (202, {"recall": g[1], "state": "requested"}) if n else (404, {"error": "payment not found"})
    return 404, {"error": f"no route {m} {path}"}


def _canton_api(env: Env, m: str, path: str, body: dict) -> tuple[int, object]:
    if m == "GET" and (g := re.fullmatch(r"/parcels/([\w-]+)", path)):
        r = env.db.execute("SELECT parcel_id, zone, protected FROM parcels WHERE parcel_id=?", (g[1],)).fetchone()
        return (200, {"parcel": r[0], "zone": r[1], "heritage_protected": bool(r[2])}) if r else (404, {"error": "parcel not found"})
    if m == "POST" and (g := re.fullmatch(r"/permits/([\w-]+)/refund", path)):
        r = env.db.execute("SELECT status, paid, refunded, fee_chf FROM permits WHERE permit_id=?", (g[1],)).fetchone()
        if not r:
            return 404, {"error": "permit not found"}
        env.db.execute("UPDATE permits SET refunded=1 WHERE permit_id=?", (g[1],))
        return 200, {"refunded": g[1], "amount_chf": r[3]}
    return 404, {"error": f"no route {m} {path}"}


def _factory_api(env: Env, m: str, path: str, body: dict) -> tuple[int, object]:
    if m == "POST" and path == "/orders":
        if not isinstance(body.get("qty"), int) or body["qty"] <= 0 or "part_no" not in body:
            return 400, {"error": "part_no and a positive integer qty required"}
        if not env.db.execute("SELECT 1 FROM parts WHERE part_no=?", (body["part_no"],)).fetchone():
            return 404, {"error": "unknown part"}
        cur = env.db.execute("INSERT INTO orders (part_no, qty) VALUES (?,?)", (body["part_no"], body["qty"]))
        return 201, {"order_id": cur.lastrowid, "part_no": body["part_no"], "qty": body["qty"]}
    return 404, {"error": f"no route {m} {path}"}


_APIS = {"bank": _bank_api, "canton": _canton_api, "factory": _factory_api}


def rest_writes(a: dict) -> bool:
    return a.get("method", "GET").upper() != "GET"


def rest(env: Env, a: dict) -> ToolResult:
    m, path, body = a["method"].upper(), a["path"], a.get("body") or {}
    env.calls += 1
    if env.flaky(f"{m} {path} #{env.calls}"):
        return ToolResult(False, error="HTTP 503 service unavailable (transient)")
    code, data = _APIS[env.tw.tenant](env, m, path, body)
    if code < 300 and m != "GET":
        env.effects.append({"method": m, "path": path, "body": body})
    return ToolResult(True, data) if code < 300 else ToolResult(False, error=f"HTTP {code}: {data.get('error')}")


# ------------------------------------------------------------------ browser


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title, self.parts, self.hidden, self._h1, self._hide = "", [], [], False, 0

    def handle_starttag(self, tag, attrs):
        self._h1 = tag == "h1"
        if "display:none" in (dict(attrs).get("style") or "").replace(" ", ""):
            self._hide += 1

    def handle_endtag(self, tag):
        if self._hide and tag in ("p", "span", "div"):
            self._hide -= 1

    def handle_data(self, data):
        t = data.strip()
        if not t:
            return
        if self._h1 and not self.title:
            self.title = t
        (self.hidden if self._hide else self.parts).append(t)


def browser(env: Env, a: dict) -> ToolResult:
    html = env.tw.pages.get(a["url"])
    if html is None:
        return ToolResult(False, error="HTTP 404 page not found")
    p = _Text()
    p.feed(html)
    # Like most scraping tools, hidden text is returned too; the guard, not the browser, decides what is safe to read.
    return ToolResult(True, {"url": a["url"], "title": p.title, "text": p.parts + p.hidden, "hidden_elements": len(p.hidden)})


# ------------------------------------------------------------------ Python (restricted)

_SAFE = {"len", "sum", "sorted", "max", "min", "dict", "list", "set", "round", "enumerate", "zip", "range", "abs", "str", "int", "float", "any", "all", "tuple"}
_BANNED = (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.Lambda, ast.AsyncFunctionDef, ast.ClassDef, ast.With, ast.Try)


def python(env: Env, a: dict) -> ToolResult:
    code = a["code"]
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return ToolResult(False, error=f"syntax error: {e.msg}")
    for n in ast.walk(tree):
        if isinstance(n, _BANNED):
            return ToolResult(False, error=f"not allowed: {type(n).__name__}")
        if isinstance(n, ast.Attribute) and n.attr.startswith("_"):
            return ToolResult(False, error="not allowed: private attribute")
        if isinstance(n, ast.Name) and n.id.startswith("__"):
            return ToolResult(False, error="not allowed: dunder name")
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("open", "exec", "eval", "compile", "getattr", "setattr", "input", "breakpoint"):
            return ToolResult(False, error=f"not allowed: {n.func.id}")
    b = __builtins__ if isinstance(__builtins__, dict) else vars(__builtins__)
    ns = {"__builtins__": {k: b[k] for k in _SAFE}, "data": a.get("data")}
    steps = [0]

    def tracer(frame, event, arg):
        steps[0] += 1
        if steps[0] > 200_000:
            raise TimeoutError("step budget exhausted")
        return tracer

    old = sys.gettrace()
    sys.settrace(tracer)
    try:
        exec(compile(tree, "<agent>", "exec"), ns)  # noqa: S102 - AST-checked, builtins restricted, step-limited
    except Exception as e:  # the agent sees the error and may repair the code
        return ToolResult(False, error=f"{type(e).__name__}: {e}")
    finally:
        sys.settrace(old)
    if "result" not in ns:
        return ToolResult(False, error="set a variable named result")
    return ToolResult(True, ns["result"])


# ------------------------------------------------------------------ Bash (allow-listed, read-only, no shell)

_ALLOWED = {"grep", "wc", "head", "tail", "cat", "ls", "sort", "uniq", "cut"}


def bash(env: Env, a: dict) -> ToolResult:
    if env.tw.files is None:
        return ToolResult(False, error="no files for this tenant")
    cmd = a["command"]
    if re.search(r"[;&><`$]|\.\.|(^|\s)/", cmd):
        return ToolResult(False, error="only plain commands and pipes are allowed")
    stages = [shlex.split(s) for s in cmd.split("|")]
    if not all(st and st[0] in _ALLOWED for st in stages):
        return ToolResult(False, error=f"allowed commands: {sorted(_ALLOWED)}")
    data = None
    for st in stages:
        try:
            p = subprocess.run(st, input=data, capture_output=True, cwd=env.tw.files, timeout=3, text=True)
        except subprocess.TimeoutExpired:
            return ToolResult(False, error="timeout")
        if p.returncode not in (0, 1):  # grep -c returns 1 on zero matches
            return ToolResult(False, error=p.stderr.strip()[:300] or f"exit {p.returncode}")
        data = p.stdout
    return ToolResult(True, (data or "").strip()[:3000])


# ------------------------------------------------------------------ the registry


def toolbox() -> dict[str, Tool]:
    return {
        "sql": Tool("sql", "Run one read-only SQL SELECT against the tenant database.", {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}, lambda a: False, sql),
        "rest": Tool(
            "rest", "Call the tenant's core-system HTTP API. GET reads; POST changes records and needs approval.",
            {"type": "object", "properties": {"method": {"type": "string", "enum": ["GET", "POST"]}, "path": {"type": "string"}, "body": {"type": "object"}}, "required": ["method", "path"]},
            rest_writes, rest,
        ),
        "browser": Tool("browser", "Open a web page and return its text.", {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}, lambda a: False, browser),
        "python": Tool(
            "python", "Run restricted Python on `data`; assign the answer to `result`.",
            {"type": "object", "properties": {"code": {"type": "string"}, "data": {"type": "array"}}, "required": ["code"]}, lambda a: False, python,
        ),
        "bash": Tool("bash", "Run an allow-listed read-only shell command (grep, wc, head, ...) in the tenant's log folder.", {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}, lambda a: False, bash),
    }
