#!/usr/bin/env python3
"""local-llm route — classify local vs cloud + model tier.

Steps: heuristic table → size-tier filter → optional health → recommend → explicit log.
Stdlib only. Pattern: local-vs-cloud-delegate.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from local_llm_endpoints import get_endpoint, health_check, resolve_base

DEFAULT_MODEL = "coder-fast"

# Historical role heuristics, not measured capability or authority evidence.
# Hosts must qualify actual model mappings before using these recommendations.
AB_TABLE: dict[str, dict[str, Any]] = {
    "summarise": {"path": "local", "model": "coder-fast", "confidence": 0.9},
    "write": {"path": "local", "model": "coder-fast", "confidence": 0.95},
    "fetch": {"path": "local", "model": "coder-fast", "confidence": 0.95},
    "search": {"path": "local", "model": "coder-fast", "confidence": 0.85},
    "ask": {"path": "local", "model": "fast", "confidence": 0.85},
    "agent": {"path": "local", "model": "coder-fast", "confidence": 0.85},
    "review": {"path": "cloud", "model": None, "confidence": 0.9},
    "security": {"path": "cloud", "model": None, "confidence": 0.95},
    "orchestrate": {"path": "cloud", "model": None, "confidence": 0.95},
    "unknown": {"path": "ask", "model": None, "confidence": 0.4},
}

SIZE_TIER: dict[str, str] = {
    "autocomplete": "slm",
    "embed": "slm",
    "coder-fast": "mid",
    "fast": "mid",
    "vision": "mid",
    "coder": "large",
    "coder-lite": "large",
}

KIND_HINTS: list[tuple[str, re.Pattern[str]]] = [
    ("security", re.compile(r"\b(security|cve|secret|credential|exploit|pwn)\b", re.I)),
    ("review", re.compile(r"\b(review|diff|pr\b|pull request|code review)\b", re.I)),
    ("orchestrate", re.compile(r"\b(orchestrat|coordinate|decide|mcq|send.?gate)\b", re.I)),
    ("summarise", re.compile(r"\b(summar(y|ise|ize)|across (many |all )?files?)\b", re.I)),
    ("write", re.compile(r"\b(write|boilerplate|generate (a |the )?file|scaffold)\b", re.I)),
    ("fetch", re.compile(r"\b(fetch|scrape|page title|https?://)\b", re.I)),
    ("search", re.compile(r"\b(search( the)? web|duckduckgo|web search)\b", re.I)),
    ("agent", re.compile(r"\b(multi.?step|agent|find todos|tool loop)\b", re.I)),
    ("ask", re.compile(r"\b(explain|what is|one sentence|q&a|question)\b", re.I)),
]


@dataclass
class RouteDecision:
    kind: str
    path: str  # local | cloud | ask
    model: str | None
    size_tier: str | None
    confidence: float
    healthy: bool | None
    reason: str
    endpoint: str
    endpoint_id: str
    brief: str


def infer_kind(brief: str, forced: str | None = None) -> str:
    if forced:
        return forced if forced in AB_TABLE else "unknown"
    for kind, rx in KIND_HINTS:
        if rx.search(brief):
            return kind
    return "unknown"


def filter_model(model: str | None, escalate: bool) -> tuple[str | None, str | None]:
    if model is None:
        return None, None
    if escalate and model in ("coder-fast", "fast"):
        model = "coder"
    tier = SIZE_TIER.get(model, "mid")
    if tier == "slm":
        return DEFAULT_MODEL, SIZE_TIER.get(DEFAULT_MODEL, "mid")
    return model, tier


def classify(
    brief: str,
    *,
    registry: dict[str, Any],
    kind: str | None = None,
    escalate: bool = False,
    check_health: bool = False,
    endpoint_id: str | None = None,
    force_local_review: bool = False,
) -> RouteDecision:
    """Recommend only; never execute work or select another host as fallback."""
    ep = get_endpoint(endpoint_id, reg=registry)
    base = resolve_base(ep.id, reg=registry)

    k = infer_kind(brief, kind)
    row = dict(AB_TABLE[k])
    if force_local_review and k == "review":
        row = {"path": "local", "model": "fast", "confidence": 0.7}

    path = row["path"]
    model, tier = filter_model(row.get("model"), escalate)
    conf = float(row["confidence"])
    reason = f"ab[{k}]→{path}"
    healthy: bool | None = None

    # Resolve role aliases using this explicitly selected host registry.
    if path == "local" and model in ("coder-fast", "fast"):
        role = "bulk" if model == "coder-fast" else "judgement"
        mapped = ep.defaults.get(role)
        if mapped:
            reason += f"; map {model}→{mapped}@{ep.id}"
            model = mapped
            tier = "mid"

    if path == "local" and check_health:
        healthy = health_check(ep)
        if not healthy:
            path = "ask"
            conf = min(conf, 0.5)
            reason += "; endpoint unhealthy → ask"
            model, tier = None, None

    if k == "unknown" and not force_local_review:
        path = "ask"
        reason = "no kind match → ask"

    return RouteDecision(
        kind=k,
        path=path,
        model=model if path == "local" else None,
        size_tier=tier if path == "local" else None,
        confidence=conf,
        healthy=healthy,
        reason=reason,
        endpoint=base,
        endpoint_id=ep.id,
        brief=brief[:500],
    )


def log_decision(decision: RouteDecision, dry_run: bool = False, *, log_path: Path | None = None) -> Path | None:
    if dry_run:
        return None
    if log_path is None:
        raise ValueError("An explicitly approved log path is required")
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    rec = asdict(decision)
    rec["ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return log_path


def decision_json(decision: RouteDecision) -> str:
    return json.dumps(asdict(decision), indent=2, ensure_ascii=False)
