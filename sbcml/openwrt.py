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

from .log import warn

import re
import subprocess
from pathlib import Path

REPO = "https://github.com/openwrt/openwrt"
SPARSE = ["/target/linux/*/Makefile", "/target/linux/*/image/*.mk", "/target/linux/*/image/Makefile",
          "/target/linux/*/dts/", "/target/linux/*/files*/arch/arm64/boot/dts/", "/target/linux/*/patches-*/",
          # what its kernels build: the config of each target and subtarget,
          # and the kernel module packages (kernel_symbols)
          "/target/linux/*/config-*", "/target/linux/*/*/config-*", "/target/linux/generic/config-*",
          "/package/kernel/linux/modules/"]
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


SOURCES = ["arch/arm64/boot/dts", "include/dt-bindings", "scripts/dtc/include-prefixes",
           "include/uapi/linux/input-event-codes.h", "arch/arm/boot/dts"]


def kernel_symbols(repo: Path, target: str, kver: str) -> set[str]:
    """The CONFIG symbols OpenWrt's kernel for a target sets (generic, the
    target's, its subtarget's config-<kernel>), and those its kernel module
    packages build (package/kernel/linux/modules/*.mk, KCONFIG): what a user of
    that target can have, built in or as a package."""
    t, _, sub = target.partition("/")
    base = repo / "target/linux"
    syms: set[str] = set()
    for f in (base / "generic" / f"config-{kver}", base / t / f"config-{kver}", base / t / sub / f"config-{kver}"):
        if f.exists():
            syms |= set(re.findall(r"(?m)^(CONFIG_\w+)=[ym]", f.read_text(errors="replace")))
    for mk in (repo / "package/kernel/linux/modules").glob("*.mk"):
        for block in re.findall(r"KCONFIG\s*[:+]?=\s*((?:.*\\\n)*.*)", _join_lines(mk.read_text(errors="replace"))):
            syms |= {s for s in re.findall(r"CONFIG_\w+(?:=[ym])?", block) if not s.endswith("=n")}
    return {s.split("=")[0] for s in syms}


def kernel_off(repo: Path, target: str, kver: str, on: set[str]) -> set[str]:
    """The CONFIG symbols OpenWrt's kernel for a target turns off
    (`# CONFIG_X is not set` in its config files) and no module package of
    it builds. Its config files list only what differs from the kernel's
    defaults, so a driver is counted unless OpenWrt turns it off."""
    t, _, sub = target.partition("/")
    base = repo / "target/linux"
    off: dict[str, bool] = {}
    for f in (base / "generic" / f"config-{kver}", base / t / f"config-{kver}", base / t / sub / f"config-{kver}"):
        if f.exists():
            text = f.read_text(errors="replace")
            for s in re.findall(r"(?m)^# (CONFIG_\w+) is not set", text):
                off[s] = True
            for s in re.findall(r"(?m)^(CONFIG_\w+)=[ym]", text):
                off[s] = False  # a later file turns it back on
    return {s for s, v in off.items() if v} - on


def _parts(text: str, prefix: str) -> str:
    """The parts of a patch (git or quilt format) touching files under prefix."""
    if re.search(r"(?m)^diff --git ", text):
        return "".join(x for x in re.split(r"(?m)^(?=diff --git )", text)[1:] if x.startswith(f"diff --git a/{prefix}"))
    return "".join(x for x in re.split(r"(?m)^(?=--- (?:a/|/dev/null))", text)[1:]
                   if re.search(rf"(?m)^\+\+\+ b/{re.escape(prefix)}", x))


def _deps(src: Path, dts: Path) -> set[str]:
    """The files a tree includes, relative to the sources (cc -M)."""
    r = subprocess.run(["cc", "-M", "-nostdinc", "-undef", "-D__DTS__", "-x", "assembler-with-cpp",
                        "-I", str(src / "scripts/dtc/include-prefixes"), "-I", str(dts.parent), str(dts)],
                       capture_output=True, text=True)
    out = set()
    for f in r.stdout.replace("\\\n", " ").split()[1:]:
        try:
            out.add(str(Path(f).resolve().relative_to(src.resolve())))
        except ValueError:
            pass
    return out


def judge(root: Path, cache: Path, pairs: dict, maps: dict[str, dict], kernel_tree: Path) -> dict:
    """Each paired board's tree as an OpenWrt target builds it, judged with
    its SoC's feature map: mainline's sources at the target's kernel release,
    the target's device tree patches applied in order, its own trees over
    them; a node's driver counted when OpenWrt's kernel or one of its module
    packages builds it (kernel_symbols, kbuild). maps: board stem -> feature
    map. Returns {stem: {target: {"features": {id: level}, "base": tag,
    "failed": [patches that did not apply]}}}."""
    import gzip
    import json
    import tempfile
    from .derive import compile_blob
    from .fdt import parse_dtb
    from .judge import judge_feature
    from .kbuild import kconfig_symbols
    from .patches import DTS
    repo = root / "work/openwrt"
    linux = root / "work/linux"
    out: dict[str, dict] = {}
    by_target: dict[tuple, list] = {}
    for stem, ds in pairs.items():
        for d in ds:
            if d.get("kernel") and stem in maps:
                by_target.setdefault((d["target"], d["kernel"]), []).append((stem, d))
    for (target, kver), items in sorted(by_target.items()):
        tag = f"v{kver}"
        try:
            drivers_src = json.loads(gzip.decompress((cache / f"{tag}.json.gz").read_bytes()))["drivers"]
        except (OSError, ValueError, KeyError):
            continue  # a release the scan does not cover
        off = kernel_off(repo, target, kver, kernel_symbols(repo, target, kver))
        tname = target.split("/")[0]
        with tempfile.TemporaryDirectory() as td:
            src = Path(td)
            # the release's tag may not be here: a run that scans nothing new
            # fetches no older tag (every target was skipped, 2026-12-03)
            try:
                from . import kernel as K
                K.fetch_tag(linux, tag)
            except Exception as ex:  # noqa: BLE001
                warn(f"OpenWrt {target}: {tag} not fetched ({type(ex).__name__}); its trees are not judged this run")
                continue
            tar = subprocess.run(["git", "-C", str(linux), "archive", tag, *SOURCES], capture_output=True, timeout=1800)
            if tar.returncode:
                warn(f"OpenWrt {target}: sources of {tag} not read ({tar.stderr.decode(errors='replace').strip()[-200:]})")
                continue
            subprocess.run(["tar", "-x", "-C", str(src)], input=tar.stdout, check=True)
            failed, failed_files = [], set()
            for f in sorted((repo / "target/linux" / tname / f"patches-{kver}").glob("*.patch")):
                # the device tree parts and the binding headers they use (a
                # clock id added by a driver patch); one already in this
                # release (-N) is left as it is
                text = f.read_text(errors="replace")
                diff = _parts(text, DTS) + _parts(text, "include/dt-bindings/")
                if diff and subprocess.run(["patch", "-p1", "-s", "-N", "-t", "--no-backup-if-mismatch", "-r", "-", "-d", str(src)],
                                           input=diff.encode(), capture_output=True).returncode:
                    failed.append(f.name)
                    failed_files |= set(re.findall(r"(?m)^\+\+\+ b/(\S+)", diff))
            # the target's own trees, over mainline's of the same name
            # the vendor directory each board's tree is in, found in the sources
            # (rockchip's DEVICE_DTS names no directory)
            where = {stem: next(iter((src / "arch/arm64/boot/dts").glob(f"*/{stem}.dts")), None) for stem, _ in items}
            vendors = {p.parent.name for p in where.values() if p}
            for own in (repo / "target/linux" / tname / "dts").glob("*.dts*"):
                for v in vendors:
                    (src / "arch/arm64/boot/dts" / v / own.name).write_bytes(own.read_bytes())
            for own in (repo / "target/linux" / tname).glob("files*/arch/arm64/boot/dts/*/*"):
                dest = src / "arch/arm64/boot/dts" / own.parent.name / own.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(own.read_bytes())
            built: dict[str, bool] = {}

            def has(c: str) -> bool:
                if c not in built:
                    files = drivers_src.get(c, [])
                    ok = False
                    for f in files:
                        need = kconfig_symbols(kernel_tree, f)
                        if need is None or not any(s in off for s in need):
                            ok = True
                            break
                    built[c] = ok
                return built[c]
            for stem, d in items:
                path = where.get(stem) or next(iter((src / "arch/arm64/boot/dts").glob(f"*/{stem}.dts")), None)
                if path is None:
                    continue
                # a patch that did not apply to a file this tree includes
                # leaves it as OpenWrt does not build it: not judged
                if failed_files and failed_files & _deps(src, path):
                    continue
                try:
                    board = parse_dtb(compile_blob(src, path))
                except Exception:  # noqa: BLE001 - a tree that does not compile is left out
                    continue
                comps = {c for n in board["nodes"].values() for c in n.get("compatible", [])}
                drivers = {c: "openwrt" for c in comps if has(c)}
                res = {f["id"]: judge_feature(f, board, drivers)["level"] for f in maps[stem]["features"]}
                out.setdefault(stem, {})[target] = {"features": res, "base": tag, "failed": failed}
    return out


def update_judged(root: Path, cache: Path, pairs: dict, maps: dict[str, dict]) -> dict:
    """cache/openwrt-judged.json: judge()'s result, worked out again only when
    OpenWrt, the pairs, the feature maps or this code changed."""
    import hashlib
    import json
    repo = root / "work/openwrt"
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if not head:
        raise RuntimeError("OpenWrt is not checked out")
    pairs = {k: v for k, v in pairs.items() if k in maps}
    key = hashlib.sha256(json.dumps([head, pairs, maps, Path(__file__).read_text()], sort_keys=True, default=str).encode()).hexdigest()[:16]
    path = cache / "openwrt-judged.json"
    try:
        old = json.loads(path.read_text())
        if old.get("key") == key:
            return old
    except (OSError, ValueError):
        pass
    data = {"key": key, "openwrt": head[:12], "boards": judge(root, cache, pairs, maps, root / "work/linux")}
    if pairs and not data["boards"]:
        raise RuntimeError("no OpenWrt tree judged")
    path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    return data
