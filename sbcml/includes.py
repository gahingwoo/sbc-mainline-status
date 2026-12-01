"""Which files a board's device tree is made of, read from the preprocessor.

`cc -E` writes a line marker each time it enters a file (flag 1) and each time
it returns to one (flag 2); followed in order they give the #include tree:
board .dts -> carrier or module .dtsi -> SoC .dtsi. Headers (.h) are left out.
Read for the newest release only, kept in cache/dts-includes.json with the
release and this code's fingerprint; recomputed when either changes, so the
scan and its cache are not touched.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

from . import kernel as K

HERE = Path(__file__).parent
DTS = "arch/arm64/boot/dts/"
_MARK = re.compile(r'^# \d+ "([^"]+)"((?: \d)*)$')


def include_tree(lines, root: str) -> list:
    """[file, [children...]] from a preprocessor's output lines."""
    top: list = [root, []]
    stack = [top]
    for line in lines:
        m = _MARK.match(line)
        if not m or m.group(1).startswith("<"):
            continue
        f, flags = m.group(1), m.group(2).split()
        if "1" in flags:
            node = [f, []]
            stack[-1][1].append(node)
            stack.append(node)
        elif "2" in flags:
            while len(stack) > 1 and stack[-1][0] != f:
                stack.pop()
    return prune(top)


def prune(node: list) -> list:
    """Device tree files only: a header's own includes are dropped with it."""
    name, kids = node
    return [name.removeprefix(DTS), [prune(k) for k in kids if k[0].endswith((".dts", ".dtsi"))]]


def board_tree(kernel: Path, dts: str) -> list:
    d = kernel / DTS / dts
    out = subprocess.run(["cc", "-E", "-nostdinc", "-undef", "-D__DTS__", "-x", "assembler-with-cpp",
                          "-I", "scripts/dtc/include-prefixes", "-I", str(d.parent.relative_to(kernel)), DTS + dts],
                         cwd=kernel, check=True, capture_output=True, text=True).stdout
    return include_tree(out.splitlines(), DTS + dts)


def code() -> str:
    return hashlib.sha256((HERE / "includes.py").read_bytes()).hexdigest()[:12]


def update(root: Path, cache: Path) -> None:
    """cache/dts-includes.json for every board tree of the newest release."""
    from .judge import load_cache
    out = cache / "dts-includes.json"
    tags, data = load_cache(cache)
    tag = tags[-1]
    try:
        have = json.loads(out.read_text())
        # current only if it has every board tree of the release (a vendor
        # added since needs its boards read)
        if have.get("tag") == tag and have.get("code") == code() and set(data[tag]["boards"]) <= set(have.get("boards", {})):
            return
    except (OSError, ValueError):
        pass
    K.checkout(root / "work/linux", tag)
    boards = {}
    for dts in sorted(data[tag]["boards"]):
        try:
            boards[dts] = board_tree(root / "work/linux", dts)
        except subprocess.CalledProcessError:
            continue
    out.write_text(json.dumps({"tag": tag, "code": code(), "boards": boards}, indent=None, sort_keys=True) + "\n")
