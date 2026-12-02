"""OpenWrt's devices, paired with mainline boards by the device tree they build.

OpenWrt (main branch, the snapshot builds) defines each device in
target/linux/<target>/image/*.mk: a `define Device/<name>` block that sets
DEVICE_VENDOR, DEVICE_MODEL and the tree it builds (DEVICE_DTS, or a target's
own variable such as SUNXI_DTS), often through a shared block it includes
($(Device/sun50i-h618)) and make variables ($$(SOC), the last word of the
device name). This reads those blocks the way make would for these few forms,
no more; a device whose tree cannot be worked out is left out, not guessed.

A device pairs with a mainline board when the tree it builds has the board's
file name. Its kernel is the target's KERNEL_PATCHVER; and where OpenWrt
carries a file of that name itself (target/linux/<target>/dts, or files*/...)
it ships its own copy rather than mainline's.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO = "https://github.com/openwrt/openwrt"
SPARSE = ["/target/linux/*/Makefile", "/target/linux/*/image/*.mk", "/target/linux/*/image/Makefile",
          "/target/linux/*/dts/", "/target/linux/*/files*/arch/arm64/boot/dts/", "/target/linux/*/patches-*/"]
# a target's kernel directory -> the vendor directory whose patchwork project
# its patches go to (patches.PROJECTS)
TARGET_VENDOR = {"rockchip": "rockchip", "sunxi": "allwinner", "mediatek": "mediatek", "bcm27xx": "broadcom",
                 "layerscape": "freescale", "imx": "freescale", "qualcommax": "qcom", "qualcommbe": "qcom"}
SELECTOR = "https://firmware-selector.openwrt.org/?version=SNAPSHOT&target={target}&id={id}"

_BLOCK = re.compile(r"^define Device/(\S+)\n(.*?)^endef", re.M | re.S)
_ASSIGN = re.compile(r"^\s*([A-Z_]+)\s*(?::=|\?=|\+=|=)\s*(.*?)\s*$")
_INCLUDE = re.compile(r"^\s*\$\((?:call\s+)?Device/([^),\s]+)\)\s*$")


def checkout(work: Path) -> Path:
    """A sparse, blobless checkout of OpenWrt's device definitions."""
    repo = work / "openwrt"
    if not (repo / ".git").exists():
        subprocess.run(["git", "clone", "-q", "--depth=1", "--filter=blob:none", "--no-checkout", REPO, str(repo)],
                       check=True, timeout=1800)
    else:
        subprocess.run(["git", "-C", str(repo), "fetch", "-q", "--depth=1", "origin", "HEAD"], check=True, timeout=1800)
        subprocess.run(["git", "-C", str(repo), "reset", "-q", "--hard", "FETCH_HEAD"], check=True)
    subprocess.run(["git", "-C", str(repo), "sparse-checkout", "set", "--no-cone", *SPARSE], check=True)
    subprocess.run(["git", "-C", str(repo), "checkout", "-q"], check=True, timeout=1800)
    return repo


def _join_lines(text: str) -> str:
    return re.sub(r"\\\n\s*", " ", text)


def blocks(target_dir: Path) -> dict[str, list[str]]:
    """Every `define Device/...` block of a target, by name, as its lines."""
    out: dict[str, list[str]] = {}
    for mk in sorted((target_dir / "image").glob("*")):
        if mk.name == "Makefile" or mk.suffix == ".mk":
            for m in _BLOCK.finditer(_join_lines(mk.read_text(errors="replace"))):
                out[m.group(1)] = m.group(2).splitlines()
    return out


def resolve(name: str, all_blocks: dict, seen: frozenset = frozenset()) -> dict[str, str]:
    """A device's variables: the blocks it includes first, its own after."""
    vals: dict[str, str] = {}
    if name in seen or name not in all_blocks:
        return vals
    for line in all_blocks[name]:
        if (m := _INCLUDE.match(line)):
            vals.update(resolve(m.group(1), all_blocks, seen | {name}))
        elif (m := _ASSIGN.match(line)):
            vals[m.group(1)] = m.group(2)
    return vals


def expand(value: str, vals: dict, device: str) -> str:
    """$$(VAR) and $(VAR) from the device's variables; the one idiom for
    the device name's last word ($(lastword $(subst _, ,$(1))))."""
    value = value.replace("$(lastword $(subst _, ,$(1)))", device.split("_")[-1]).replace("$(1)", device)
    for _ in range(4):
        new = re.sub(r"\$\$?\(([A-Z_]+)\)", lambda m: vals.get(m.group(1), m.group(0)), value)
        if new == value:
            break
        value = new
    return value


def devices(repo: Path) -> list[dict]:
    """Each OpenWrt device that builds a tree: target, its subtarget, name,
    vendor, model, trees (vendor/stem), the target's kernel."""
    out = []
    for tdir in sorted((repo / "target/linux").iterdir()):
        mf = tdir / "Makefile"
        if not mf.exists():
            continue
        kmatch = re.search(r"^KERNEL_PATCHVER:=\s*(\S+)", mf.read_text(errors="replace"), re.M)
        allb = blocks(tdir)
        for mk in sorted(p for p in (tdir / "image").glob("*") if p.suffix == ".mk" or p.name == "Makefile"):
            text = _join_lines(mk.read_text(errors="replace"))
            # TARGET_DEVICES lines, with the subtarget an `ifeq ($(SUBTARGET),x)`
            # around them names (image/Makefile); a .mk file is its subtarget
            found, sub = [], mk.stem if mk.suffix == ".mk" else None
            for line in text.splitlines():
                if (m := re.match(r"\s*ifeq\s*\(\$\(SUBTARGET\),\s*([\w-]+)\)", line)):
                    sub = m.group(1)
                elif re.match(r"\s*endif", line) and mk.suffix != ".mk":
                    sub = None
                elif (m := re.match(r"\s*TARGET_DEVICES\s*\+=\s*(.+)", line)):
                    found += [(n, sub) for n in m.group(1).split()]
            for name, subtarget in found:
                # every device starts from the target's Device/Default
                vals = {**resolve("Default", allb), **resolve(name, allb)}
                raw = vals.get("DEVICE_DTS") or vals.get("SUNXI_DTS") or ""
                trees = expand(raw, vals, name).split()  # expand first: the idiom has spaces
                # the file name is what pairs; a directory left as a make
                # variable ($(DTS_DIR)) does not matter
                trees = [t for t in trees if "$" not in t.rsplit("/", 1)[-1]]
                if trees:
                    out.append({"target": f"{tdir.name}/{subtarget or 'generic'}", "id": name,
                                "vendor": expand(vals.get("DEVICE_VENDOR", ""), vals, name),
                                "model": expand(vals.get("DEVICE_MODEL", ""), vals, name),
                                "trees": trees, "kernel": kmatch.group(1) if kmatch else None})
    return out


def own_trees(repo: Path) -> set[str]:
    """File names of the device trees OpenWrt carries itself."""
    base = repo / "target/linux"
    return {p.stem for p in base.glob("*/dts/*.dts")} | {p.stem for p in base.glob("*/files*/arch/arm64/boot/dts/*/*.dts")}


def pair(devs: list[dict], own: set[str], mainline_stems: set[str]) -> dict[str, list[dict]]:
    """Mainline board stem -> the OpenWrt devices that build its tree."""
    out: dict[str, list[dict]] = {}
    for d in devs:
        for t in d["trees"]:
            stem = t.rsplit("/", 1)[-1]
            if stem in mainline_stems:
                out.setdefault(stem, []).append({**d, "own_tree": stem in own,
                                                 "url": SELECTOR.format(target=d["target"].replace("/", "%2F"), id=d["id"])})
    return out


def update(root: Path, cache: Path, mainline_stems: set[str]) -> dict:
    """cache/openwrt.json: OpenWrt's devices paired with mainline boards."""
    import json
    repo = checkout(root / "work")
    devs = devices(repo)
    if not devs:
        raise RuntimeError("no OpenWrt device parsed: OpenWrt may have changed how it defines them")
    pairs = pair(devs, own_trees(repo), mainline_stems)
    rev = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    data = {"openwrt": rev, "devices": len(devs), "boards": pairs}
    (cache / "openwrt.json").write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    return data


def update_patches(root: Path, cache: Path, tags: list[str]) -> dict:
    """cache/openwrt-patches.json: the device tree patches of each OpenWrt
    target that builds a board here (target/linux/<target>/patches-<kernel>),
    each followed as Armbian's are (patches.follow)."""
    import json
    from .patches import follow
    repo = root / "work/openwrt"
    data = json.loads((cache / "openwrt.json").read_text())
    targets = {d["target"].split("/")[0]: d["kernel"] for ds in data["boards"].values() for d in ds}
    dirs = {f"{t}/patches-{k}": {"vendor": TARGET_VENDOR.get(t, ""), "branches": [t], "kernel": k}
            for t, k in targets.items() if k and (repo / "target/linux" / t / f"patches-{k}").is_dir()}
    out, total, nxt = follow(root, cache, repo / "target/linux", dirs, tags)
    if dirs and not total:
        raise RuntimeError("no OpenWrt device tree patch parsed: OpenWrt may have moved its patches")
    res = {"openwrt": data.get("openwrt"), "release": tags[-1], "next": nxt, "dirs": out}
    (cache / "openwrt-patches.json").write_text(json.dumps(res, indent=1, sort_keys=True) + "\n")
    return res
