"""Get kernel release trees cheaply.

One local repository, shallow-fetched one tag at a time with
``--filter=blob:none`` and a sparse checkout limited to the paths we parse.
Unchanged blobs are shared between tags, so each extra tag costs only what
changed.  A tag's tree is only needed while scanning it; results are cached.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REMOTE = "https://github.com/torvalds/linux"
# linux-next: what the next release is likely to bring (a preview, nothing more)
NEXT_REMOTE = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git"

SPARSE = [
    "/arch/arm64/boot/dts/",
    "/include/dt-bindings/",
    "/include/uapi/linux/input-event-codes.h",  # dt-bindings/input/linux-event-codes.h symlinks here
    "/scripts/dtc/include-prefixes/",
    # the two 32-bit dtsi arm64 boards include (Chromebook gru, rk3399pro Dalang
    # carrier); all of arch/arm took minutes per tag to fetch
    "/arch/arm/boot/dts/cros-ec-*.dtsi",
    "/arch/arm/boot/dts/**/cros-ec-*.dtsi",
    "/arch/arm/boot/dts/**/rockchip-radxa-dalang-carrier.dtsi",
    # Allwinner H5 boards share their tree with H3 ones under arch/arm
    "/arch/arm/boot/dts/sunxi-*.dtsi",
    "/arch/arm/boot/dts/**/sunxi-*.dtsi",
    # Raspberry Pi 3 and 4: the arm64 tree includes the whole 32-bit one
    "/arch/arm/boot/dts/bcm2*",
    "/arch/arm/boot/dts/**/bcm2*",
    "/arch/arm/boot/dts/bcm283x*",
    "/arch/arm/boot/dts/**/bcm283x*",
    "/drivers/**/*.c",
    "/sound/**/*.c",
    # some match tables live in headers (onboard_usb_dev.h: the USB hubs)
    "/drivers/**/*.h",
    "/sound/**/*.h",
    "/drivers/**/Makefile",  # driver file -> Kconfig symbol (sbcml/kbuild.py)
    "/sound/**/Makefile",
    # PCI vendor ids a PCI id table names by macro (sbcml/drivers.py)
    "/include/linux/pci_ids.h",
]

def sparse_key() -> str:
    """Identifies the checkout a scan used, so failures are retried only after it changes."""
    import hashlib
    return hashlib.sha256("\n".join(SPARSE).encode()).hexdigest()[:12]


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
    # linux-next's commits are not in torvalds/linux: blobs for a next tag
    # must come lazily from linux-next itself, so it is a promisor remote too
    if "next" not in git(repo, "remote", capture=True).split():
        git(repo, "remote", "add", "next", NEXT_REMOTE)
        git(repo, "config", "remote.next.promisor", "true")
        git(repo, "config", "remote.next.partialclonefilter", "blob:none")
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


def latest_next_tag() -> str:
    """The newest next-YYYYMMDD tag of linux-next."""
    out = subprocess.run(["git", "ls-remote", "--tags", "--refs", NEXT_REMOTE, "next-*"],
                         check=True, text=True, stdout=subprocess.PIPE, timeout=120).stdout
    tags = [line.split("refs/tags/")[1] for line in out.splitlines() if re.search(r"refs/tags/next-\d{8}$", line)]
    return max(tags)


def fetch_tag(repo: Path, tag: str, attempts: int = 3, timeout: int = 300, remote: str = "origin") -> None:
    """Shallow-fetch one tag (its commit and trees; blobs on demand), unless
    it is here: `git show tag:path` then reads any file at that release."""
    ensure_repo(repo)
    if subprocess.run(["git", "-C", str(repo), "rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}"],
                      capture_output=True).returncode == 0:
        return
    for n in range(1, attempts + 1):
        try:
            subprocess.run(["git", "-C", str(repo), "fetch", "-q", "--depth=1", "--filter=blob:none", "--no-tags",
                            remote, f"refs/tags/{tag}:refs/tags/{tag}"], check=True, timeout=timeout)
            return
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
            if n == attempts:
                raise


def checkout(repo: Path, tag: str, attempts: int = 3, timeout: int = 300, remote: str = "origin") -> None:
    """Shallow-fetch one tag and check it out. A fetch that stalls (it has, on
    a quiet connection, with no CPU and no socket for minutes) is killed after
    `timeout` seconds and tried again."""
    ensure_repo(repo)
    have = subprocess.run(["git", "-C", str(repo), "rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}"],
                          capture_output=True).returncode == 0
    for n in range(1, 0 if have else attempts + 1):  # a tag fetched before needs no network
        try:
            subprocess.run(["git", "-C", str(repo), "fetch", "-q", "--depth=1", "--filter=blob:none", "--no-tags",
                            remote, f"refs/tags/{tag}:refs/tags/{tag}"], check=True, timeout=timeout)
            break
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as e:
            if n == attempts:
                raise
            print(f"[{tag}] fetch failed ({type(e).__name__}), retrying {n}/{attempts - 1}", file=sys.stderr)
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "-f", tag], check=True, timeout=3 * timeout)
