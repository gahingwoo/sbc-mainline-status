"""What a built kernel actually supports: compatibles from its module aliases.

Reads an unpacked kernel package (lib/modules/<ver>/):
  modules.alias            "alias of:N*T*C<compatible> <module>"   (=m drivers)
  modules.builtin.modinfo  "<mod>.alias=of:N*T*C<compatible>"      (=y drivers)

Judging a board against this index instead of the source index answers
"enabled in the DT, but is the driver built into this kernel?" — the gap
the source-only index cannot see (a driver can exist and be =n in the
config).

Only drivers with MODULE_DEVICE_TABLE(of, ...) emit aliases.  A few
built-in-only drivers (clocks, pinctrl, ...) have none, so a miss here is
a lead to check, not a verdict.
"""

from __future__ import annotations

import re
from pathlib import Path

ALIAS_RE = re.compile(r"of:N\*T\*C(.+?)(?:C\*)?$")


def built_compatibles(modules_dir: Path) -> dict[str, list[str]]:
    """compatible -> [module name or 'builtin:<name>'] for one kernel build."""
    idx: dict[str, set[str]] = {}
    alias = modules_dir / "modules.alias"
    for line in alias.read_text().splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "alias":
            m = ALIAS_RE.match(parts[1])
            if m:
                idx.setdefault(m.group(1), set()).add(parts[2])
    builtin = modules_dir / "modules.builtin.modinfo"
    if builtin.exists():
        for rec in builtin.read_bytes().split(b"\0"):
            mod, _, rest = rec.decode("utf-8", "replace").partition(".alias=")
            if rest:
                m = ALIAS_RE.match(rest)
                if m:
                    idx.setdefault(m.group(1), set()).add("builtin:" + mod)
    return {k: sorted(v) for k, v in idx.items()}


OBJ_LINE = re.compile(r"^\s*([\w.-]+?)-(\$\(CONFIG_(\w+)\)|y|objs)\s*[:+]?=\s*(.*)$")


def _makefile_rules(mk: Path) -> list[tuple[str, str | None, list[str]]]:
    """(target, CONFIG symbol or None for -y/-objs, objects) per assignment line."""
    text = re.sub(r"\\\n", " ", mk.read_text(errors="replace"))
    rules = []
    for line in text.splitlines():
        m = OBJ_LINE.match(line)
        if m:
            rules.append((m.group(1), m.group(3), m.group(4).split()))
    return rules


def kconfig_symbols(kernel: Path, src: str) -> list[str] | None:
    """CONFIG symbols that must all be y/m for drivers/.../foo.c to be built.

    Follows composite objects (bar-y += foo.o; obj-$(CONFIG_X) += bar.o).
    None if the Makefile doesn't say (unusual build rules)."""
    path = kernel / src
    mk = path.parent / "Makefile"
    if not mk.exists():
        return None
    rules = _makefile_rules(mk)
    need: list[str] = []
    obj = path.stem + ".o"
    for _ in range(4):  # composite chains are short
        hit = next(((t, sym) for t, sym, objs in rules if obj in objs), None)
        if hit is None:
            return None
        target, sym = hit
        if sym:
            need.append(sym)
        if target == "obj":
            return need
        obj = target + ".o"
    return None


def read_config(path: Path) -> dict[str, str]:
    return parse_config(path.read_text())


def parse_config(text: str) -> dict[str, str]:
    cfg = {}
    for line in text.splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            k, v = line.split("=", 1)
            cfg[k[len("CONFIG_"):]] = v
    return cfg


def built_index(unpacked: Path, kernel: Path, source_drivers: dict[str, list[str]]) -> dict[str, list[str]]:
    """Driver index for one built kernel: alias tables, then, for compatibles
    with no alias (builtin_platform_driver and friends), the Kconfig symbols
    of their source files checked against the kernel's config."""
    idx = built_compatibles(find_modules_dir(unpacked))
    configs = sorted(unpacked.glob("boot/config-*"))
    if not configs:
        return idx
    cfg = read_config(configs[0])
    for compat, files in source_drivers.items():
        if compat in idx:
            continue
        for f in files:
            syms = kconfig_symbols(kernel, f)
            if syms and all(cfg.get(s) in ("y", "m") for s in syms):
                idx.setdefault(compat, []).append("config:" + "+".join(syms))
                break
    return idx


def find_modules_dir(unpacked: Path) -> Path:
    hits = sorted(unpacked.glob("lib/modules/*/modules.alias")) + sorted(unpacked.glob("usr/lib/modules/*/modules.alias"))
    if not hits:
        raise FileNotFoundError(f"no lib/modules/*/modules.alias under {unpacked}")
    return hits[0].parent
