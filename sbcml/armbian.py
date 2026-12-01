"""Armbian board inventory, via Armbian's own static parser.

armbian/build ships lib/tools/info/board-inventory.py: pure Python, no
docker, reads every config/boards/* file the same way Armbian's CI does.
Using it instead of our own regexes means Armbian fixes the parser when
they change the board file format.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def board_inventory(armbian: Path) -> dict[str, dict]:
    script = armbian / "lib/tools/info/board-inventory.py"
    if not script.exists():
        raise FileNotFoundError(f"{script} missing — is {armbian} an armbian/build checkout?")
    res = subprocess.run([sys.executable, "-I", str(script)], cwd=armbian, check=True,
                         capture_output=True, text=True)
    inv = json.loads(res.stdout)
    if len(inv) < 50:  # sanity: a format change that silently drops boards must fail loudly
        raise RuntimeError(f"Armbian inventory returned only {len(inv)} boards; refusing to continue")
    return inv


def armbian_commit(armbian: Path) -> str:
    return subprocess.run(["git", "-C", str(armbian), "log", "-1", "--format=%h %cs"],
                          capture_output=True, text=True).stdout.strip()
