"""Compile board .dts files the way the kernel does, then read the DTB.

cpp + dtc resolve ``#include``, ``&label { }`` overrides and
``/delete-node/``, so the result is the board's final tree, not our
guess at it.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from .fdt import parse_dtb

# `cc -E` rather than `cpp`: clang's cpp driver mishandles -o, `cc -E` works on gcc and clang.


def compile_dts(kernel: Path, dts: Path) -> dict:
    with tempfile.TemporaryDirectory() as td:
        pp = Path(td) / "board.pp"
        dtb = Path(td) / "board.dtb"
        subprocess.run(
            ["cc", "-E", "-nostdinc", "-undef", "-D__DTS__", "-x", "assembler-with-cpp",
             "-I", str(kernel / "scripts/dtc/include-prefixes"),
             "-I", str(dts.parent),
             str(dts), "-o", str(pp)],
            check=True, capture_output=True, text=True,
        )
        subprocess.run(["dtc", "-q", "-@", "-I", "dts", "-O", "dtb", "-o", str(dtb), str(pp)],
                       check=True, capture_output=True, text=True)
        tree = parse_dtb(dtb.read_bytes())
    tree["root_compatible"] = tree["nodes"].get("/", {}).get("compatible", [])
    return tree


def board_dts_files(kernel: Path, vendor: str, soc_prefixes: list[str]) -> list[Path]:
    """Board .dts files of a vendor directory; "*" in soc_prefixes means all of them."""
    d = kernel / "arch/arm64/boot/dts" / vendor
    if "*" in soc_prefixes:
        return sorted(d.glob("*.dts"))
    return sorted(p for p in d.glob("*.dts") if any(p.name.startswith(s + "-") for s in soc_prefixes))
