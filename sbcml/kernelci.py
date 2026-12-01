"""Boot results from KernelCI's labs, for the boards it runs.

"Described" says the tree and drivers are there, not that the board works.
KernelCI boots mainline and next kernels on real boards in its labs; its
dashboard's API gives, per hardware platform, the boots and tests of a time
window in one request. Platforms are named after the board's .dts file, so
they pair with ours by name. Only a summary is kept; a request that fails
keeps the last one.
"""

from __future__ import annotations

import json
import re
import time
import urllib.request
from pathlib import Path

from .net import urlopen

API = ("https://dashboard.kernelci.org/api/hardware/?origin=maestro"
       "&startTimestampInSeconds={start}&endTimestampInSeconds={end}")
DASHBOARD = "https://dashboard.kernelci.org/hardware/{platform}"
DAYS = 30


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def fetch(days: int = DAYS) -> list[dict]:
    end = int(time.time())
    req = urllib.request.Request(API.format(start=end - days * 86400, end=end), headers={"User-Agent": "sbc-mainline/0.1"})
    d = json.loads(urlopen(req, timeout=180).read())
    if isinstance(d, str):  # the API sometimes double-encodes
        d = json.loads(d)
    return d["hardware"]


def pair(platforms: list[dict], dts_stems: list[str]) -> dict[str, dict]:
    """dts stem -> its platform's summary. The name exactly, or the only
    stem that reads the same without separators (rk3568-rock3a is
    rk3568-rock-3a)."""
    stems = set(dts_stems)
    by_norm: dict[str, list[str]] = {}
    for s in stems:
        by_norm.setdefault(_norm(s), []).append(s)
    out = {}
    for h in platforms:
        p = h.get("platform") or ""
        stem = p if p in stems else (by_norm[_norm(p)][0] if len(by_norm.get(_norm(p), [])) == 1 else None)
        if not stem:
            continue
        b, t = h.get("boot_status_summary") or {}, h.get("test_status_summary") or {}
        out[stem] = {"platform": p, "days": DAYS, "url": DASHBOARD.format(platform=p),
                     "boot": {k: b.get(k, 0) for k in ("PASS", "FAIL", "INCONCLUSIVE")},
                     "tests": {k: t.get(k, 0) for k in ("PASS", "FAIL", "INCONCLUSIVE")}}
    return out
