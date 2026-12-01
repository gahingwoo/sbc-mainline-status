"""Get kernel release trees cheaply.

One local repository, shallow-fetched one tag at a time with
``--filter=blob:none`` and a sparse checkout limited to the paths we parse.
Unchanged blobs are shared between tags, so each extra tag costs only what
changed.  A tag's tree is only needed while scanning it; results are cached.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REMOTE = "https://github.com/torvalds/linux"

SPARSE = [
    "/arch/arm64/boot/dts/",
    "/include/dt-bindings/",
    "/include/uapi/linux/input-event-codes.h",  # dt-bindings/input/linux-event-codes.h symlinks here
    "/scripts/dtc/include-prefixes/",
    "/drivers/**/*.c",
    "/sound/**/*.c",
    "/drivers/**/Makefile",  # driver file -> Kconfig symbol (sbcml/kbuild.py)
    "/sound/**/Makefile",
]

RELEASE_RE = re.compile(r"^v(\d+)\.(\d+)$")


def git(repo: Path, *args: str, capture: bool = False) -> str:
    res = subprocess.run(["git", "-C", str(repo), *args], check=True, text=True,
                         stdout=subprocess.PIPE if capture else None)
    return res.stdout if capture else ""


def ensure_repo(repo: Path) -> None:
    if not (repo / ".git").exists():
        repo.mkdir(parents=True, exist_ok=True)
        git(repo, "init", "-q")
        git(repo, "remote", "add", "origin", REMOTE)
        git(repo, "config", "extensions.partialClone", "origin")
        git(repo, "config", "remote.origin.promisor", "true")
        git(repo, "config", "remote.origin.partialclonefilter", "blob:none")
    # Always re-apply so SPARSE edits take effect on existing checkouts.
    git(repo, "sparse-checkout", "set", "--no-cone", *SPARSE)


def tag_key(tag: str) -> tuple[int, int]:
    m = RELEASE_RE.match(tag)
    if not m:
        raise ValueError(f"not a release tag: {tag}")
    return int(m.group(1)), int(m.group(2))


def remote_release_tags(since: str) -> list[str]:
    """Release tags (vX.Y, no -rc) at or after ``since``, oldest first."""
    out = subprocess.run(["git", "ls-remote", "--tags", "--refs", REMOTE, "v*"],
                         check=True, text=True, stdout=subprocess.PIPE).stdout
    tags = [line.split("refs/tags/")[1] for line in out.splitlines()]
    rel = [t for t in tags if RELEASE_RE.match(t) and tag_key(t) >= tag_key(since)]
    return sorted(rel, key=tag_key)


def checkout(repo: Path, tag: str) -> None:
    ensure_repo(repo)
    git(repo, "fetch", "-q", "--depth=1", "--filter=blob:none", "--no-tags", "origin", f"refs/tags/{tag}:refs/tags/{tag}")
    git(repo, "checkout", "-q", "-f", tag)
