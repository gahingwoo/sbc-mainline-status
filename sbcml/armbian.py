"""Armbian board inventory, via Armbian's own static parser.

armbian/build ships lib/tools/info/board-inventory.py: pure Python, no
docker, reads every config/boards/* file the same way Armbian's CI does.
Using it instead of our own regexes means Armbian fixes the parser when
they change the board file format.
"""

from __future__ import annotations

import fnmatch
import functools
import gzip
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from .net import urlopen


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


# ---------------------------------------------------------------- branches --
#
# Which kernel package a board gets per branch is set in its family file:
#   case $BRANCH in
#       current) declare -g KERNEL_MAJOR_MINOR="6.18"; declare -g LINUXFAMILY=rockchip64 ;;
#   esac
# Family files `source` shared includes first and override after.  We read
# only top-level `case $BRANCH` blocks and plain assignments; anything set
# inside functions or other conditionals is invisible, so a branch with no
# resolved value is reported as unknown rather than guessed.

_SOURCE_RE = re.compile(r'^\s*source\s+"\$\{BASH_SOURCE%/\*\}/([^"]+)"', re.M)
_CASE_RE = re.compile(r'^\s*case\s+"?\$\{?BRANCH\}?"?\s+in\s*$')
# A case label is a list of glob patterns: `current)`, `legacy | oldlts)`, `vendor*)`.
_LABEL_RE = re.compile(r"""^\s*([\w*?\[\].\-|\s"']+)\)\s*(?:#.*)?$""")
_ASSIGN_RE = re.compile(r'''^\s*(?:declare\s+-g\s+)?(LINUXFAMILY|KERNEL_MAJOR_MINOR|KERNELSOURCE|KERNELPATCHDIR|KERNEL_PATCH_ARCHIVE_BASE)=["']?([^"'\s]+)["']?''')


def _parse_family_file(path: Path, entries: list, top: dict) -> None:
    """Append (patterns, key, value) in the order bash would apply them."""
    text = path.read_text(errors="replace")
    for inc in _SOURCE_RE.findall(text):
        p = path.parent / inc
        if p.exists():
            _parse_family_file(p, entries, top)
    depth = 0          # nesting of `case` inside a BRANCH block
    patterns: list[str] | None = None
    in_branch_case = False
    for line in text.splitlines():
        s = line.split("#", 1)[0] if not line.lstrip().startswith("#") else ""
        if not in_branch_case:
            if _CASE_RE.match(s):
                in_branch_case, patterns, depth = True, None, 0
                continue
            m = _ASSIGN_RE.match(s)
            if m and not line.startswith((" ", "\t")):
                top[m.group(1)] = m.group(2)
            continue
        if re.match(r"^\s*case\b", s):
            depth += 1
        elif re.match(r"^\s*esac\b", s):
            if depth == 0:
                in_branch_case, patterns = False, None
            else:
                depth -= 1
        elif depth == 0 and (m := _LABEL_RE.match(s)):
            patterns = [b.strip().strip("\"'") for b in m.group(1).split("|") if b.strip()]
        elif depth == 0 and s.strip() == ";;":
            patterns = None
        elif patterns and (m := _ASSIGN_RE.match(s)):
            entries.append((patterns, m.group(1), m.group(2)))


@functools.lru_cache(maxsize=None)
def _family_entries(armbian: Path, boardfamily: str) -> tuple[tuple, dict] | None:
    fam = armbian / "config/sources/families" / f"{boardfamily}.conf"
    if not fam.exists():
        return None
    entries: list = []
    top: dict[str, str] = {}
    _parse_family_file(fam, entries, top)
    return tuple(entries), top


_OVERLAY_RE = re.compile(r"^\s*dtoverlay=([\w.-]+)\s*$")
_SECTION_RE = re.compile(r"^\s*\[(\w+)\]\s*$")


def patch_dir(armbian: Path, boardfamily: str, branch: str) -> str | None:
    """Where a branch's kernel patches live, as armbian/build works it out
    (config/sources/common.conf): KERNELPATCHDIR where the family sets it,
    else archive/<KERNEL_PATCH_ARCHIVE_BASE or LINUXFAMILY>-<KERNEL_MAJOR_MINOR>."""
    parsed = _family_entries(armbian, boardfamily)
    if parsed is None:
        return None
    entries, top = parsed
    vals = dict(top)
    for patterns, key, value in entries:
        if any(fnmatch.fnmatchcase(branch, p) for p in patterns):
            vals[key] = value
    mm, fam = vals.get("KERNEL_MAJOR_MINOR"), vals.get("LINUXFAMILY", boardfamily)
    if not mm:
        return None
    d = vals.get("KERNELPATCHDIR") or f"archive/{vals.get('KERNEL_PATCH_ARCHIVE_BASE') or fam}-{mm}"
    return d.replace("${KERNEL_MAJOR_MINOR}", mm).replace("${LINUXFAMILY}", fam).replace("${BRANCH}", branch)


def default_overlays(armbian: Path, boardfamily: str) -> list[str]:
    """Overlays the family's config.txt loads on every model (Raspberry Pi:
    vc4-kms-v3d, which turns display and GPU on): `dtoverlay=` lines outside
    any [model] section, or under [all]. Parameters after a comma are left
    out, and so is a line that has them (dwc2,dr_mode=host is CM5's)."""
    fam = armbian / "config/sources/families" / f"{boardfamily}.conf"
    if not fam.exists():
        return []
    out, section, end = [], None, None
    for line in fam.read_text(errors="replace").splitlines():
        if end is None:
            # only the here-document written to config.txt
            if (m := re.search(r"<<-?\s*'?(\w+)'?\s*>\s*\S*config\.txt", line)):
                end, section = m.group(1), None
            continue
        if line.strip() == end:
            end = None
        elif m := _SECTION_RE.match(line):
            section = m.group(1)
        elif (m := _OVERLAY_RE.match(line)) and section in (None, "all"):
            out.append(m.group(1))
    return out


def family_branch(armbian: Path, boardfamily: str, branch: str) -> dict:
    """{"LINUXFAMILY": ..., "KERNEL_MAJOR_MINOR": ...} for one branch of a
    BOARDFAMILY, applying every matching case label in file order, as bash
    would.  {} when no case label in the family matches the branch."""
    parsed = _family_entries(armbian, boardfamily)
    if parsed is None:
        return {}
    entries, top = parsed
    out: dict[str, str] = {}
    for patterns, key, value in entries:
        if any(fnmatch.fnmatchcase(branch, p) for p in patterns):
            out[key] = value
    if out:
        out.setdefault("LINUXFAMILY", top.get("LINUXFAMILY", boardfamily))
        # set for every branch outside the case (ls1046a's KERNELSOURCE)
        for k in ("KERNELSOURCE", "KERNEL_MAJOR_MINOR"):
            if k in top:
                out.setdefault(k, top[k])
    return out


# --------------------------------------------------------------------- apt --

APT_PACKAGES = "https://apt.armbian.com/dists/{dist}/main/binary-arm64/Packages.gz"
_KVER_RE = re.compile(r"__(\d+\.\d+(?:\.\d+)?(?:-rc\d+)?)-")


def _vkey(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else -1 for x in re.split(r"[.\-]", v))


def fetch_apt_index(dest: Path, dist: str = "noble") -> Path:
    from .armbian_kernels import _fetch
    dest.write_bytes(_fetch(APT_PACKAGES.format(dist=dist), timeout=60))
    return dest


def kernel_versions(packages_gz: Path) -> dict[str, dict]:
    """linux-image-<branch>-<family> -> newest {"armbian": "26.11.4", "kernel": "7.3.6"}."""
    best: dict[str, dict] = {}
    for stanza in gzip.decompress(packages_gz.read_bytes()).decode("utf-8", "replace").split("\n\n"):
        f = dict(l.split(": ", 1) for l in stanza.splitlines() if ": " in l and not l.startswith(" "))
        name = f.get("Package", "")
        if not name.startswith("linux-image-"):
            continue
        m = _KVER_RE.search(f.get("Filename", ""))
        if not m:
            continue
        cur = best.get(name)
        if cur is None or _vkey(f["Version"]) > _vkey(cur["armbian"]):
            best[name] = {"armbian": f["Version"], "kernel": m.group(1)}
    return best


# ------------------------------------------------------------------ u-boot --
#
# Boards whose file sets no BOOT_FDT_FILE (Armbian's rockchip64 family lets
# U-Boot pick the dtb) still name their U-Boot defconfig in BOOTCONFIG, and
# mainline U-Boot's defconfig names the board's tree in
# CONFIG_DEFAULT_DEVICE_TREE, by its mainline kernel name since U-Boot builds
# from the kernel's trees (OF_UPSTREAM). That links the board with no person
# deciding. A defconfig mainline U-Boot lacks (Armbian carries its own) gives
# no link.

UBOOT_RAW = "https://raw.githubusercontent.com/u-boot/u-boot/master/configs/{}"
_DEFCONFIG_RE = re.compile(r"^[A-Za-z0-9_.+-]+_defconfig$")


def armbian_uboot_trees(armbian: Path, defconfigs: set[str]) -> dict[str, str]:
    """defconfig -> the tree Armbian's own U-Boot patches name for it
    (patch/u-boot/*: a defconfig added by a patch, or a whole file), for the
    defconfigs mainline U-Boot lacks. Only where every patch that adds the
    defconfig names the same tree (mkspi's two name two: none)."""
    import subprocess
    if not defconfigs or not (armbian / ".git").exists():
        return {}
    try:
        subprocess.run(["git", "-C", str(armbian), "sparse-checkout", "add", "patch/u-boot"],
                       check=False, capture_output=True, timeout=1800)
    except subprocess.TimeoutExpired as ex:
        raise RuntimeError("armbian/build patch/u-boot could not be fetched") from ex
    base = armbian / "patch/u-boot"
    found: dict[str, set[str]] = {}
    hunk = re.compile(r"^\+\+\+ b/configs/(\S+_defconfig)\n(.*?)(?=^diff |^\+\+\+ |\Z)", re.M | re.S)
    for p in sorted(base.rglob("*")) if base.exists() else []:
        if not p.is_file():
            continue
        if p.name in defconfigs and p.parent.name == "configs":  # a whole defconfig file
            if m := re.search(r'^CONFIG_DEFAULT_DEVICE_TREE="([^"]+)"', p.read_text(errors="replace"), re.M):
                found.setdefault(p.name, set()).add(m.group(1))
            continue
        if p.suffix != ".patch":
            continue
        for h in hunk.finditer(p.read_text(errors="replace")):
            if h.group(1) in defconfigs and (m := re.search(r'^\+CONFIG_DEFAULT_DEVICE_TREE="([^"]+)"', h.group(2), re.M)):
                found.setdefault(h.group(1), set()).add(m.group(1))
    out = {}
    for cfg, trees in found.items():
        stems = {t.rsplit("/", 1)[-1] for t in trees}
        if len(stems) == 1:
            out[cfg] = max(trees, key=len)  # with its vendor directory where one patch gives it
    return out


def uboot_default_trees(defconfigs: set[str], cache_file: Path) -> tuple[dict[str, str | None], list[str]]:
    """defconfig -> its CONFIG_DEFAULT_DEVICE_TREE ("rockchip/rk3399-rock64"),
    or None when mainline U-Boot has no such defconfig. Looked up again every
    run; a lookup that fails keeps the answer from cache_file (committed, so
    a network problem never drops a link)."""
    try:
        cached = json.loads(cache_file.read_text())
    except (OSError, ValueError):
        cached = {}
    out, warnings = {}, []
    for cfg in sorted(defconfigs):
        if not _DEFCONFIG_RE.match(cfg):
            continue
        req = urllib.request.Request(UBOOT_RAW.format(cfg), headers={"User-Agent": "sbc-mainline/0.1"})
        try:
            text = urlopen(req, timeout=30).read().decode("utf-8", "replace")
            m = re.search(r'^CONFIG_DEFAULT_DEVICE_TREE="([^"]+)"', text, re.M)
            out[cfg] = m.group(1) if m else None
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                out[cfg] = None  # not in mainline U-Boot: Armbian's own
            else:
                out[cfg] = cached.get(cfg)
                warnings.append(f"U-Boot {cfg}: HTTP {ex.code}; kept the last answer")
        except Exception as ex:  # noqa: BLE001
            out[cfg] = cached.get(cfg)
            warnings.append(f"U-Boot {cfg}: {type(ex).__name__}; kept the last answer")
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    return out, warnings
