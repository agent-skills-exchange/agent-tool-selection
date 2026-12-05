#!/usr/bin/env python3
"""Requested CSV and route-log summaries. Estimates are not provider billing."""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any



def _parse_cost(cell: str) -> float | None:
    s = (cell or "").strip()
    if not s:
        return None
    if s.lower() == "free":
        return 0.0
    s = s.replace("$", "").replace(",", "")
    try:
        number = float(s)
        return number if math.isfinite(number) and number >= 0 else None
    except ValueError:
        return None


def _parse_int(cell: str) -> int | None:
    s = (cell or "").strip().replace(",", "")
    if not s:
        return None
    try:
        number = float(s)
        return int(number) if math.isfinite(number) and number >= 0 and number.is_integer() else None
    except ValueError:
        return None


def _median(vals: list[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    n = len(s)
    mid = n // 2
    if n % 2:
        return float(s[mid])
    return float(s[mid - 1] + s[mid]) / 2.0


def summarize_csv(path: Path) -> dict[str, Any]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    if not rows:
        return {"path": str(path), "events": 0}

    def col(*names: str) -> str | None:
        keys = {k.lower(): k for k in (rows[0].keys() if rows else [])}
        for n in names:
            if n.lower() in keys:
                return keys[n.lower()]
        return None

    c_tokens = col("Total Tokens", "total tokens", "tokens")
    c_out = col("Output Tokens", "output tokens")
    c_in_nocache = col("Input (w/o Cache Write)", "input (w/o cache write)")
    c_cost = col("Cost", "cost")
    c_date = col("Date", "date", "timestamp")
    c_model = col("Model", "model")

    total_tokens = 0
    total_cost = 0.0
    free_events = 0
    paid_events = 0
    unknown_cost_events = 0
    models: Counter[str] = Counter()
    dates: list[str] = []
    totals: list[float] = []
    active: list[float] = []  # output + input without cache write

    for row in rows:
        tok = _parse_int(row.get(c_tokens or "", "") if c_tokens else "")
        total_tokens += tok or 0
        if tok is not None:
            totals.append(float(tok))
        out_t = _parse_int(row.get(c_out or "", "") if c_out else "")
        in_nc = _parse_int(row.get(c_in_nocache or "", "") if c_in_nocache else "")
        if out_t is not None and in_nc is not None:
            active.append(float(out_t + in_nc))
        cost = _parse_cost(row.get(c_cost or "", "") if c_cost else "")
        if cost is None:
            unknown_cost_events += 1
        elif cost == 0.0:
            free_events += 1
        else:
            paid_events += 1
            total_cost += cost
        if c_model:
            models[row.get(c_model, "") or "?"] += 1
        if c_date and row.get(c_date):
            dates.append(row[c_date])

    avg_tokens = (total_tokens / len(totals)) if totals else None
    med_tokens = _median(totals)
    med_active = _median(active)
    return {
        "path": str(path),
        "events": len(rows),
        "total_tokens": total_tokens,
        "total_cost_usd": round(total_cost, 4),
        "free_events": free_events,
        "paid_events": paid_events,
        "unknown_cost_events": unknown_cost_events,
        "unknown_token_events": len(rows) - len(totals),
        "unknown_active_token_events": len(rows) - len(active),
        "avg_tokens_per_event": round(avg_tokens, 1) if avg_tokens is not None else None,
        "averages_cover_known_values_only": True,
        "median_tokens_per_event": round(med_tokens, 1),
        "median_active_tokens_per_event": round(med_active, 1),
        "models_top": models.most_common(8),
        "date_first": dates[-1] if dates else None,
        "date_last": dates[0] if dates else None,
        "note": "Prefer median_active (output + input w/o cache) for attribution; totals are cache-heavy.",
    }


def summarize_routes(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(path)
    by_path: Counter[str] = Counter()
    by_kind: Counter[str] = Counter()
    by_endpoint: Counter[str] = Counter()
    local_n = 0
    entries = 0
    invalid_entries = 0
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                invalid_entries += 1
                continue
            if not isinstance(rec, dict) or any(
                    key in rec and not isinstance(rec[key], str)
                    for key in ('path', 'kind', 'endpoint_id', 'endpoint')):
                invalid_entries += 1
                continue
            entries += 1
            pth = rec.get("path") or "?"
            by_path[pth] += 1
            by_kind[rec.get("kind") or "?"] += 1
            if rec.get("endpoint_id"):
                by_endpoint[rec["endpoint_id"]] += 1
            elif rec.get("endpoint"):
                # URL-only legacy
                by_endpoint[str(rec["endpoint"])] += 1
            if pth == "local":
                local_n += 1
    return {
        "path": str(path),
        "entries": entries,
        "invalid_entries": invalid_entries,
        "local": local_n,
        "cloud": by_path.get("cloud", 0),
        "ask": by_path.get("ask", 0),
        "by_path": dict(by_path),
        "by_kind": dict(by_kind),
        "by_endpoint": dict(by_endpoint),
    }


def attribute(csv_sum: dict[str, Any], route_sum: dict[str, Any]) -> dict[str, Any]:
    """Rough savings: local route hits × median active tokens × $/MTok from paid spend.

    Uses median (output + input w/o cache), not mean Total Tokens (cache-skewed).
    """
    local_n = int(route_sum.get("local") or 0)
    active = csv_sum.get('median_active_tokens_per_event')
    per_hit = float(active if active is not None else csv_sum.get('median_tokens_per_event') or 0)
    paid = int(csv_sum.get("paid_events") or 0)
    cost = float(csv_sum.get("total_cost_usd") or 0)
    tokens = int(csv_sum.get("total_tokens") or 0)

    usd_per_mtok = None
    if tokens > 0 and cost > 0:
        usd_per_mtok = (cost / tokens) * 1_000_000

    avoided_tokens = local_n * per_hit
    avoided_usd = None
    if usd_per_mtok is not None:
        avoided_usd = round((avoided_tokens / 1_000_000) * usd_per_mtok, 4)
    incomplete = (csv_sum.get('unknown_cost_events', 0)
                  or csv_sum.get('unknown_token_events', 0)
                  or csv_sum.get('unknown_active_token_events', 0)
                  or route_sum.get('invalid_entries', 0)
                  or not csv_sum.get('events'))
    if incomplete:
        avoided_tokens, avoided_usd = None, None
        usd_per_mtok = None

    return {
        "local_route_hits": local_n,
        "assumed_tokens_per_hit": per_hit,
        "token_basis": "median_active_tokens_per_event",
        "estimated_avoided_tokens": round(avoided_tokens, 1) if avoided_tokens is not None else None,
        "usd_per_million_tokens_from_csv": round(usd_per_mtok, 4) if usd_per_mtok else None,
        "estimated_avoided_usd": avoided_usd,
        "incomplete_inputs": bool(incomplete),
        "caveat": (
            "Approximate: CSV events ≠ route decisions 1:1; cache inflates Total Tokens; "
            "orchestration stays on cloud; $0 Free/included rows still use tokens."
        ),
        "paid_events_in_csv": paid,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="local-llm cost: CSV + route attribution")
    p.add_argument("--csv", required=True, help="Explicit authorised usage CSV")
    p.add_argument("--route-log", required=True, help="Explicit authorised route log")
    args = p.parse_args(argv)

    csv_path = Path(args.csv)
    if not csv_path.is_file():
        print("ERROR: the explicitly supplied usage CSV is missing", flush=True)
        return 1

    csv_sum = summarize_csv(csv_path)
    route_sum = summarize_routes(Path(args.route_log))
    attr = attribute(csv_sum, route_sum)
    out = {"csv": csv_sum, "routes": route_sum, "attribution": attr}
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
