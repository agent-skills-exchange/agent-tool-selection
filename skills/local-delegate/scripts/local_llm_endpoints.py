#!/usr/bin/env python3
"""Explicit host-owned endpoint registry and HTTP client. Stdlib only."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from dataclasses import dataclass
from pathlib import Path
from typing import Any

@dataclass
class Endpoint:
    id: str
    name: str
    url: str
    api: str
    gpu: str
    reach: str
    defaults: dict[str, str]
    raw: dict[str, Any]

    @property
    def base(self) -> str:
        parts = urlsplit(self.url)
        if (parts.scheme not in ('http', 'https') or not parts.hostname
                or parts.username is not None or parts.password is not None
                or parts.query or parts.fragment
                or any(ord(char) <= 32 or ord(char) == 127 for char in self.url)):
            raise ValueError('Endpoint must be an HTTP(S) URL without credentials, query or fragment')
        return self.url.rstrip("/")


def load_registry(path: Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as f:
        return json.load(f)


def list_endpoint_ids(reg: dict[str, Any] | None = None) -> list[str]:
    if reg is None:
        raise ValueError("An explicit registry is required")
    return sorted((reg.get("endpoints") or {}).keys())


def get_endpoint(
    endpoint_id: str | None = None,
    *,
    reg: dict[str, Any] | None = None,
) -> Endpoint:
    if reg is None:
        raise ValueError("An explicit registry is required")
    eid = (
        endpoint_id
        or reg.get("default")
        or ""
    )
    rows = reg.get("endpoints") or {}
    if eid not in rows:
        raise KeyError(f"unknown endpoint {eid!r}; known: {sorted(rows)}")
    row = rows[eid]
    return Endpoint(
        id=row["id"],
        name=row.get("name", eid),
        url=row["url"],
        api=row.get("api", "openai"),
        gpu=row.get("gpu", ""),
        reach=row.get("reach", ""),
        defaults=dict(row.get("defaults") or {}),
        raw=row,
    )


def resolve_base(endpoint_id: str | None = None, *, reg: dict[str, Any]) -> str:
    """Resolve only the explicitly supplied registry; no ambient configuration."""
    return get_endpoint(endpoint_id, reg=reg).base


def health_check(ep: Endpoint, timeout: float = 3.0) -> bool:
    paths = list(ep.raw.get("health_paths") or ["/v1/models"])
    for path in paths:
        if not isinstance(path, str) or not path.startswith('/') or path.startswith('//') or '?' in path or '#' in path:
            raise ValueError('Health path must be a same-endpoint path without query or fragment')
        try:
            with urllib.request.urlopen(f"{ep.base}{path}", timeout=timeout) as r:
                if 200 <= r.status < 300:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            continue
    return False


def list_models(ep: Endpoint, timeout: float = 5.0) -> list[str]:
    try:
        with urllib.request.urlopen(f"{ep.base}/v1/models", timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return []
    out: list[str] = []
    for row in data.get("data") or []:
        mid = row.get("id")
        if mid:
            out.append(str(mid))
    return out


def chat(
    ep: Endpoint,
    model: str,
    prompt: str,
    *,
    max_tokens: int = 2000,
    temperature: float = 0.2,
    timeout: float = 900,
) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    req = urllib.request.Request(
        f"{ep.base}/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    choices = data.get("choices") or []
    if not choices:
        return ""
    msg = choices[0].get("message") or {}
    return (msg.get("content") or "").strip()


def cmd_endpoints_print(endpoint_id: str | None = None, *, reg: dict[str, Any], check: bool = False) -> None:
    ids = [endpoint_id] if endpoint_id else list_endpoint_ids(reg)
    print(
        json.dumps(
            {
                "default": reg.get("default"),
                "policy": reg.get("policy"),
                "scoring": reg.get("scoring"),
            },
            indent=2,
        )
    )
    print()
    for eid in ids:
        ep = get_endpoint(eid, reg=reg)
        healthy = health_check(ep) if check else None
        models = list_models(ep) if check and healthy else []
        print(
            json.dumps(
                {
                    "id": ep.id,
                    "name": ep.name,
                    "url": ep.url,
                    "api": ep.api,
                    "gpu": ep.gpu,
                    "reach": ep.reach,
                    "defaults": ep.defaults,
                    "healthy": healthy,
                    "models": models[:20],
                },
                indent=2,
            )
        )
        print()
