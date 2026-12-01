"""Index which compatible strings some in-tree driver claims.

Scans ``drivers/`` and ``sound/`` (.c and .h: a few tables live in headers,
such as onboard_usb_dev.h) for ``.compatible = "..."`` entries (the
of_device_id tables).  Crude but robust: it finds the string whether
the table uses designated initialisers, macros around the table, or
``OF_EARLYCON_DECLARE``/``CLK_OF_DECLARE`` style helpers.
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

COMPAT_RE = re.compile(rb'\.compatible\s*=\s*"([^"]+)"')
# Early/declare helpers: CLK_OF_DECLARE(name, "compat", fn), IRQCHIP_DECLARE, TIMER_OF_DECLARE, ...
DECLARE_RE = re.compile(rb'\b[A-Z_]+_DECLARE(?:_DRIVER)?\s*\(\s*\w+\s*,\s*"([^"]+)"')


def index_drivers(kernel: Path) -> dict[str, list[str]]:
    idx: dict[str, set[str]] = defaultdict(set)
    for top in ("drivers", "sound"):
        for f in sorted((kernel / top).rglob("*.[ch]")):
            data = f.read_bytes()
            if b"compatible" not in data and b"_DECLARE" not in data:
                continue
            rel = str(f.relative_to(kernel))
            for m in COMPAT_RE.finditer(data):
                idx[m.group(1).decode("ascii", "replace")].add(rel)
            for m in DECLARE_RE.finditer(data):
                idx[m.group(1).decode("ascii", "replace")].add(rel)
    return {k: sorted(v) for k, v in idx.items()}
