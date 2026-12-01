"""Which version of the code made a cache file.

Every cache file records the fingerprint of the code that extracted it; a run
whose code differs throws the file away and extracts it again. Nobody has to
remember to bump a schema number, and a cache can never silently outlive the
code that wrote it. Conclusions (described, partial, since which release)
are not cached at all: they are judged afresh on every run.

The fingerprint is a hash of each module's syntax tree with docstrings
dropped, so comments and wording do not force a rescan; any change to what
the code does does.
"""

from __future__ import annotations

import ast
import hashlib
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent

# What turns a kernel tag into cache/<tag>.json.gz. kernel.py is represented
# by its sparse checkout list only: its fetch and retry logic does not change
# what is extracted.
SCAN_MODULES = ("scan", "dts", "fdt", "drivers")
# What turns an Armbian kernel package into cache/armbian/*.json.gz. It also
# reads the mainline driver sources (for the Kconfig fallback), so the scan
# fingerprint is part of it.
ARMBIAN_MODULES = ("armbian_kernels", "fdt", "kbuild")


def _module_tree(name: str) -> str:
    return source_tree((HERE / f"{name}.py").read_text())


def source_tree(source: str) -> str:
    """The syntax tree of some Python source, docstrings dropped, as text."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            node.body = body[1:] or [ast.Pass()]
    return ast.dump(tree, include_attributes=False)


def _hash(parts: list[str]) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode())
        h.update(b"\0")
    return h.hexdigest()[:16]


@lru_cache(maxsize=None)
def scan_code() -> str:
    from .kernel import sparse_key
    return _hash([_module_tree(m) for m in SCAN_MODULES] + [sparse_key()])


@lru_cache(maxsize=None)
def armbian_code() -> str:
    return _hash([_module_tree(m) for m in ARMBIAN_MODULES] + [scan_code()])
