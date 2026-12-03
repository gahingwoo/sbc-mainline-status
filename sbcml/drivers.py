"""Index which compatible strings some in-tree driver claims.

Scans ``drivers/`` and ``sound/`` (.c and .h: a few tables live in headers,
such as onboard_usb_dev.h) for ``.compatible = "..."`` entries (the
of_device_id tables).  Crude but robust: it finds the string whether
the table uses designated initialisers, macros around the table, or
``OF_EARLYCON_DECLARE``/``CLK_OF_DECLARE`` style helpers.

Also the names in I2C and SPI device id tables, as "i2c:<name>" and
"spi:<name>": a device tree node on those buses binds a driver whose id table
has its compatible's part after the comma (the bus cores match the client's
name, which of_modalias takes from the compatible), as rtc-rx8025.c takes
epson,rx8035 with no of_device_id entry for it.
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

COMPAT_RE = re.compile(rb'\.compatible\s*=\s*"([^"]+)"')
# Early/declare helpers: CLK_OF_DECLARE(name, "compat", fn), IRQCHIP_DECLARE, TIMER_OF_DECLARE, ...
DECLARE_RE = re.compile(rb'\b[A-Z_]+_DECLARE(?:_DRIVER)?\s*\(\s*\w+\s*,\s*"([^"]+)"')
# struct i2c_device_id x[] = { { "rx8035", 1 }, { .name = "pcf8563" }, ... };
BUS_TABLE_RE = re.compile(rb'struct\s+(i2c|spi)_device_id\s+\w+\s*\[\s*\]\s*=\s*\{(.*?)\n\}\s*;', re.S)
BUS_NAME_RE = re.compile(rb'\{\s*(?:\.name\s*=\s*)?"([^"]+)"')


def index_drivers(kernel: Path) -> dict[str, list[str]]:
    idx: dict[str, set[str]] = defaultdict(set)
    for top in ("drivers", "sound"):
        for f in sorted((kernel / top).rglob("*.[ch]")):
            data = f.read_bytes()
            if b"compatible" not in data and b"_DECLARE" not in data and b"_device_id" not in data:
                continue
            rel = str(f.relative_to(kernel))
            for m in COMPAT_RE.finditer(data):
                idx[m.group(1).decode("ascii", "replace")].add(rel)
            for m in DECLARE_RE.finditer(data):
                idx[m.group(1).decode("ascii", "replace")].add(rel)
            for t in BUS_TABLE_RE.finditer(data):
                for n in BUS_NAME_RE.finditer(t.group(2)):
                    idx[f"{t.group(1).decode()}:{n.group(1).decode('ascii', 'replace')}"].add(rel)
    return {k: sorted(v) for k, v in idx.items()}


def bus_name_match(compatible: str, full: dict[str, list[str]], bus: str) -> list[str] | None:
    """The drivers a node on an I2C or SPI bus binds by its id table: its
    compatible's part after the comma, as the bus core matches it."""
    if "," not in compatible:
        return None
    return full.get(f"{bus}:{compatible.split(',', 1)[1]}")
