#!/usr/bin/env python3
"""Slim A/B compare across local endpoints. Stdlib only.

Synthetic heuristics, not execution-based capability qualification.
Bulk = speed-weighted above the configured quality floor;
judgement = quality-only (speed logged, not ranked).
"""
from __future__ import annotations

import argparse
import ast
import json
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from local_llm_endpoints import chat, get_endpoint, health_check, load_registry

REVIEW_DIFF = """diff --git a/src/calc.py b/src/calc.py
index 6a43e12..095dc77 100644
--- a/src/calc.py
+++ b/src/calc.py
@@ -1,5 +1,7 @@
 def divide(a, b):
+    # BUG: no zero check
     return a / b
 
 def percent(part, whole):
-    return (part / whole) * 100
+    # BUG: wrong formula (missing * 100), and divides by part
+    return part / whole
"""

SLIM_TASKS: list[dict[str, Any]] = [
    {
        "id": "ask_tailscale",
        "kind_score": "judgement",
        "role": "judgement",
        "prompt": "In exactly one sentence: what is Tailscale?",
    },
    {
        "id": "write_hello",
        "kind_score": "bulk",
        "role": "bulk",
        "prompt": (
            'Write only a Python function hello(name: str) -> str that returns exactly '
            'f"Hello, {name}!". No imports, no tests, no markdown.'
        ),
    },
    {
        "id": "review_diff",
        "kind_score": "judgement",
        "role": "judgement",
        "prompt": (
            "Review this diff. List concrete bugs only, bullet points, max 5 lines.\n\n"
            + REVIEW_DIFF
        ),
    },
]


def _score_ask(text: str) -> float:
    t = text.lower()
    hits = 0
    for kw in ("vpn", "mesh", "overlay", "wireguard", "private network", "tailscale"):
        if kw in t:
            hits += 1
    if hits >= 2:
        return 5.0
    if hits == 1:
        return 4.0
    if "network" in t:
        return 3.0
    return 2.0


def _score_write(text: str) -> float:
    # Strip fences
    body = text.strip()
    if body.startswith("```"):
        body = re.sub(r"^```(?:python)?\n?", "", body)
        body = re.sub(r"\n?```$", "", body)
    try:
        tree = ast.parse(body)
    except SyntaxError:
        return 1.0
    fn = None
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "hello":
            fn = node
            break
    if fn is None:
        return 2.0
    # Inspect only the restricted AST data representation below; no compilation.
    if len(tree.body) != 1 or len(fn.body) != 1 or not isinstance(fn.body[0], ast.Return):
        return 2.0
    if fn.decorator_list or fn.args.defaults or fn.args.kw_defaults or fn.args.posonlyargs:
        return 2.0
    if len(fn.args.args) != 1 or fn.args.vararg or fn.args.kwarg or fn.args.kwonlyargs:
        return 2.0
    argument = fn.args.args[0].arg

    def value(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name) and node.id == argument:
            return "Casey"
        if isinstance(node, ast.JoinedStr):
            return "".join(value(item) for item in node.values)
        if isinstance(node, ast.FormattedValue) and node.conversion == -1 and node.format_spec is None:
            return value(node.value)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return value(node.left) + value(node.right)
        raise ValueError("outside the non-executing syntax rubric")

    try:
        out = value(fn.body[0].value)
    except (ValueError, RecursionError):
        return 2.5
    return 5.0 if out == "Hello, Casey!" else 3.0


def _score_review(text: str) -> float:
    t = text.lower()
    # Discriminator: comment says divides by part / missing *100 — real bug is missing *100
    # Hallucination: inventing wrong operands (e.g. whole/part swapped as primary)
    good = 0
    if "* 100" in t or "missing" in t and "100" in t or "not multipl" in t:
        good += 2
    if "percent" in t or "percentage" in t:
        good += 1
    if "zero" in t or "divid" in t and "zero" in t:
        good += 0.5
    # Penalty for operand hallucination as the main claim without *100
    if re.search(r"divid(es|e|ing).*(part|wrong operand)", t) and "100" not in t:
        good -= 1.5
    if "comment" in t and ("misleading" in t or "says" in t or "claims" in t):
        good += 1
    score = 2.0 + good
    return float(max(1.0, min(5.0, score)))


SCORERS = {
    "ask_tailscale": _score_ask,
    "write_hello": _score_write,
    "review_diff": _score_review,
}


def run_one(ep_id: str, model: str, task: dict[str, Any], *, registry: dict[str, Any]) -> dict[str, Any]:
    ep = get_endpoint(ep_id, reg=registry)
    t0 = time.perf_counter()
    err = None
    text = ""
    try:
        text = chat(ep, model, task["prompt"], max_tokens=2000)
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
    wall = time.perf_counter() - t0
    quality = None
    if err is None:
        quality = SCORERS[task["id"]](text)
    return {
        "endpoint": ep_id,
        "model": model,
        "task": task["id"],
        "kind_score": task["kind_score"],
        "role": task["role"],
        "wall_s": round(wall, 3),
        "quality": quality,
        "error": err,
        "response_preview": (text[:500] if text else ""),
    }


def pick_winners(rows: list[dict[str, Any]], floor: float = 4.0) -> dict[str, Any]:
    if not math.isfinite(floor) or not 1 <= floor <= 5:
        raise ValueError('Quality floor must be on the declared 1–5 rubric')
    by_task: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_task.setdefault(r["task"], []).append(r)

    winners: dict[str, Any] = {}
    for task_id, cands in by_task.items():
        ok = [c for c in cands if c.get("quality") is not None and c.get("error") is None]
        if not ok:
            winners[task_id] = {"winner": None, "reason": "all failed"}
            continue
        kind = ok[0]["kind_score"]
        if kind == "bulk":
            above = [c for c in ok if (c["quality"] or 0) >= floor]
            if not above:
                winners[task_id] = {"winner": None, "reason": f"no candidate meets quality floor {floor}"}
                continue
            pool = above
            pool = sorted(pool, key=lambda c: (c["wall_s"], -(c["quality"] or 0)))
            reason = f"speed among quality>={floor}"
            w = pool[0]
            winners[task_id] = {
                "mode": "speed_weighted",
                "winner": {"endpoint": w["endpoint"], "model": w["model"]},
                "quality": w["quality"],
                "wall_s": w["wall_s"],
                "reason": reason,
            }
        else:
            pool = sorted(ok, key=lambda c: -(c["quality"] or 0))
            w = pool[0]
            winners[task_id] = {
                "mode": "quality_only",
                "winner": {"endpoint": w["endpoint"], "model": w["model"]},
                "quality": w["quality"],
                "wall_s": w["wall_s"],
                "reason": "highest quality; speed not ranked",
            }
    return winners


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Compare local LLM endpoints (slim pack)")
    p.add_argument(
        "--endpoints",
        required=True,
        help="Comma-separated endpoint ids",
    )
    p.add_argument("--out", required=True, help="New private output directory; never overwritten")
    p.add_argument("--registry", required=True, type=Path, help="Explicit host-owned registry")
    args = p.parse_args(argv)

    reg = load_registry(args.registry)
    floor = float(((reg.get("scoring") or {}).get("bulk") or {}).get("quality_floor", 4.0))
    ep_ids = [x.strip() for x in args.endpoints.split(",") if x.strip()]
    if not ep_ids or len(set(ep_ids)) != len(ep_ids):
        raise ValueError('Choose distinct, explicit endpoint IDs')
    selected = [get_endpoint(eid, reg=reg) for eid in ep_ids]
    if not math.isfinite(floor) or not 1 <= floor <= 5:
        raise ValueError('Quality floor must be on the declared 1–5 rubric')
    for ep in selected:
        ep.base  # Validate every destination before any request.
        if any(not isinstance(ep.defaults.get(role), str) or not ep.defaults[role]
               for role in ('bulk', 'judgement')):
            raise ValueError('Both qualified model roles must be configured')
    out_dir = Path(args.out)
    out_dir.mkdir(mode=0o700, parents=True, exist_ok=False)

    rows: list[dict[str, Any]] = []
    for ep in selected:
        eid = ep.id
        if not health_check(ep):
            for task in SLIM_TASKS:
                rows.append({'endpoint': eid, 'model': ep.defaults[task['role']],
                             'task': task['id'], 'kind_score': task['kind_score'],
                             'role': task['role'], 'wall_s': 0, 'quality': None,
                             'error': 'Endpoint health observation failed', 'response_preview': ''})
            continue
        bulk = ep.defaults.get("bulk")
        judgement = ep.defaults.get("judgement")
        for task in SLIM_TASKS:
            model = bulk if task["role"] == "bulk" else judgement
            print(f"run {eid}/{model} {task['id']} ...", flush=True)
            rows.append(run_one(eid, model, task, registry=reg))

    winners = pick_winners(rows, floor=floor)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report = {
        "ts": ts,
        "pack": "slim",
        "quality_floor": floor,
        "scoring": reg.get("scoring"),
        "rows": rows,
        "winners": winners,
    }
    out_path = out_dir / "compare.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out_path), "winners": winners}, indent=2))
    return 0 if rows and all(row["error"] is None for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
