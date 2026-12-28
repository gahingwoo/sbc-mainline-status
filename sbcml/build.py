"""Generate data/boards.json — the one file pages and outside users read.

One record per mainline board .dts in scope, plus the Armbian boards in
scope that have no mainline dts.  The format is versioned ("schema"); bump
it on any incompatible change so consumers can refuse what they don't know.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from .net import urlopen

import yaml

from .armbian import armbian_commit, armbian_uboot_trees, board_inventory, family_branch, kernel_versions, uboot_default_trees
from .log import warn
from .judge import LEVELS, judge_soc, load_cache, map_files, since
from .match import match_boards

SCHEMA = 1
KERNEL_ORG = "https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/tree/arch/arm64/boot/dts/{dts}?h={tag}"
ARMBIAN_PAGE = "https://armbian.com/boards/{board}"
# Armbian's board photos, the ones its own board pages show. Linked, not
# copied: they are mostly the vendors' pictures.
ARMBIAN_IMAGE = "https://cache.armbian.com/images/272/{board}.png"


# last run's photos: a check that fails for any reason but "not there" keeps
# the photo, so a network hiccup does not change the data and redeploy
PREV_IMAGES: dict[str, str] = {}


def armbian_image(board: str) -> str | None:
    """The photo URL if Armbian has one for this board, else None."""
    url = ARMBIAN_IMAGE.format(board=board)
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "sbc-mainline/0.1"})
    try:
        with urlopen(req, timeout=15) as r:
            return url if r.status == 200 and r.headers.get("Content-Type", "").startswith("image/") else None
    except urllib.error.HTTPError as ex:
        return None if ex.code in (403, 404, 410) else PREV_IMAGES.get(board)
    except Exception:  # noqa: BLE001 - timeout, DNS, reset: keep what we had
        return PREV_IMAGES.get(board)
SUPPORT = {"conf": "standard", "csc": "community", "wip": "work in progress", "eos": "end of support",
           "tvb": "tv box", "md": "unknown"}


def _changes(cells: dict, tags: list[str]) -> list[list[str]]:
    """[[tag, level], ...] only where the level changes (board absent = skipped)."""
    out, prev = [], None
    for t in tags:
        c = cells.get(t)
        if c is None:
            continue
        if c["level"] != prev:
            out.append([t, c["level"]])
            prev = c["level"]
    return out


def soc_of(root_compatible: list, family: str, base: bool = False) -> str:
    """The SoC from the root compatibles: the last match, as they go board ->
    chip -> family, and a reference board's own name can look like a chip's."""
    # Qualcomm lists the exact chip first and its base after (qcom,qcs6490 then
    # qcom,qcm6490); the others go board -> chip -> family
    # (base: the chip family a map groups by, the last one either way)
    order = root_compatible if any(c.startswith("qcom,") for c in root_compatible) and not base else reversed(root_compatible)
    return next((next(g for g in m.groups() if g) for c in order if (m := SOC_COMPAT.fullmatch(c))), family)


def vendor_kernel(branch: str, family: dict) -> bool:
    """A vendor (BSP) kernel: the vendor branch, or one built from a source
    other than mainline (rk35xx legacy from armbian/linux-rockchip). Allwinner's
    legacy is an older mainline with patches, so it is not."""
    src = family.get("KERNELSOURCE", "")
    return branch == "vendor" or bool(src) and "MAINLINE" not in src and "kernel.org" not in src


def _armbian_record(board: str, info: dict, armbian: Path, kv: dict, tags: list[str], images: bool = True) -> dict:
    v = info["BOARD_TOP_LEVEL_VARS"]
    branches = {}
    for br in info["BOARD_POSSIBLE_BRANCHES"]:
        f = family_branch(armbian, str(v.get("BOARDFAMILY", "")), br)
        lf = f.get("LINUXFAMILY")
        pkg = f"linux-image-{br}-{lf}" if lf else None
        apt = kv.get(pkg) if pkg else None
        kernel = apt["kernel"] if apt else None
        mm = ".".join(kernel.split(".")[:2]).split("-")[0] if kernel else f.get("KERNEL_MAJOR_MINOR")
        rec = {"package": pkg, "kernel": kernel, "armbian_version": apt["armbian"] if apt else None,
               "kernel_major_minor": mm,
               # current/edge are mainline + patches: point at the matching mainline column
               "mainline_tag": f"v{mm}" if not vendor_kernel(br, f) and mm and f"v{mm}" in tags else None,
               "vendor_kernel": vendor_kernel(br, f)}
        if apt is None:
            rec["note"] = "no package found in the Armbian apt index"
        elif f.get("KERNEL_MAJOR_MINOR") and f["KERNEL_MAJOR_MINOR"] != mm:
            rec["note"] = f"armbian/build checkout says {f['KERNEL_MAJOR_MINOR']}, apt has {mm}: checkout is stale"
        branches[br] = rec
    from .armbian import default_overlays
    return {"id": board, "name": v.get("BOARD_NAME"), "vendor": v.get("BOARD_VENDOR"),
            "family": v.get("BOARDFAMILY"),
            "overlays": default_overlays(armbian, str(v.get("BOARDFAMILY", ""))),
            # overlays made for this board alone (its screens, its slots)
            "board_overlays": v.get("OVERLAY_PREFIX_BOARD") or None,
            "support": SUPPORT.get(info["BOARD_SUPPORT_LEVEL"], info["BOARD_SUPPORT_LEVEL"]),
            "maintainers": info.get("BOARD_MAINTAINERS", []), "page": ARMBIAN_PAGE.format(board=board),
            "image": armbian_image(board) if images else None,
            "branches": branches}


def _primaries(feat: dict) -> list[list[str]] | None:
    """The feature's own node in each alternative, as alias lists; None for a
    board-level feature (RTC, USB-C controller), which has no SoC node."""
    if "requires" in feat:
        return [feat["requires"][0].split("|")]
    if "any_of" in feat:
        return [alt[0].split("|") for alt in feat["any_of"]]
    return None


# Buses whose children are separate chips on the board (PMIC, RTC, codec,
# Type-C controller, Wi-Fi/Bluetooth written into the DT, Ethernet PHY).
_BUS_RE = re.compile(r"^(i2c|spi|mmc|pcie|serial|usb)@|^mdio(@|$)")
# Ethernet PHYs bind by the ID read from the chip, not by compatible.
# Chips the kernel binds by the ID their bus reports, not by a DT match
# table: USB and PCI devices named by vendor/product ID, and SDIO functions
# (on an mmc bus: Wi-Fi modules such as brcm,bcm4329-fmac).
_ENUM_RE = re.compile(r"^(usb|pci)[0-9a-f]{3,4},[0-9a-f]{3,4}")
_PHY_ID_RE = re.compile(r"^ethernet-phy-(id[0-9a-f]{4}\.[0-9a-f]{4}|ieee802\.3-c2[22])$")


def peripherals(dts: str, present: list[str], data: dict) -> list[dict]:
    """Chips on the board's buses, as its device tree in the latest release
    has them: whether they are enabled, whether an in-tree driver claims
    them, and since when. Only what the DT describes; a Wi-Fi module found by
    USB or PCIe enumeration, not written into the DT, is not here."""
    latest = data[present[-1]]["boards"][dts]
    out = []
    for path, node in sorted(latest["nodes"].items()):
        parent = path.rsplit("/", 1)[0]
        if not _BUS_RE.match(parent.rsplit("/", 1)[-1]) or not node["compatible"]:
            continue
        compat = node["compatible"]
        by_id = any(_PHY_ID_RE.match(c) for c in compat)
        bus = parent.rsplit("/", 1)[-1].split("@")[0]
        by_bus = bus in ("mmc", "pcie", "usb") or any(_ENUM_RE.match(c) for c in compat)
        first = driver_since = None
        for t in present:
            n = data[t]["boards"][dts]["nodes"].get(path)
            if n is None:
                continue
            first = first or t
            if driver_since is None and any(c in data[t]["drivers"] for c in n["compatible"]):
                driver_since = t
        out.append({"path": path, "name": path.rsplit("/", 1)[-1], "compatible": compat[0],
                    "bus": parent.rsplit("/", 1)[-1].split("@")[0], "enabled": node["status"] == "okay",
                    "match": "driver" if driver_since else ("id" if by_id else ("bus" if by_bus else "none")),
                    "driver_since": driver_since, "since": first})
    return out


def releases(boards: list[dict], tags: list[str]) -> list[dict]:
    """Per release, newest first: boards that arrived, features that became
    described on boards already there, and features that stopped being."""
    out = []
    for i, t in enumerate(tags):
        added = sorted(b["id"] for b in boards if b["first_tag"] == t)
        gained, lost = [], []
        prev = tags[i - 1] if i else None
        for b in boards:
            if b["first_tag"] == t or prev is None:
                continue
            for fid, f in b["features"].items():
                before = after = None
                for ct, lvl in f["changes"]:
                    if tags.index(ct) <= tags.index(prev):
                        before = lvl
                    if tags.index(ct) <= i:
                        after = lvl
                if after == "described" and before != "described":
                    gained.append({"board": b["id"], "feature": fid})
                elif before == "described" and after != "described":
                    lost.append({"board": b["id"], "feature": fid, "to": after})
        if added or gained or lost:
            out.append({"tag": t, "boards_added": added, "described": gained, "no_longer_described": lost})
    return list(reversed(out))


def soc_support(fm: dict, tags: list[str], data: dict, judged: dict, devices: dict | tuple = ()) -> dict:
    """Per feature, Collabora-style columns derived from the scans:
    soc_dt  first release whose SoC device tree has the feature's node,
    driver  first release in which an in-tree driver claims that node, counted
            from when the node exists (the cached driver index only holds
            compatibles some board uses, so an older driver shows as the
            release the node arrived in),
    and how many boards describe it in the latest release."""
    roots = fm["root_compatible"]
    roots = [roots] if isinstance(roots, str) else roots
    out = {}
    for feat in fm["features"]:
        prim = _primaries(feat)
        rec: dict = {"soc_dt": None, "driver": None}
        if prim is not None:
            for t in tags:
                d = data[t]
                for b in d["boards"].values():
                    if not any(r in b["root_compatible"] for r in roots):
                        continue
                    for names in prim:
                        path = next((b["labels"][n] for n in names if n in b["labels"]), None)
                        node = b["nodes"].get(path) if path else None
                        if node is None:
                            continue
                        rec["soc_dt"] = rec["soc_dt"] or t
                        if rec["driver"] is None and any(c in d["drivers"] for c in node["compatible"]):
                            rec["driver"] = t
                if rec["soc_dt"] and rec["driver"]:
                    break
        latest = tags[-1]
        cells = [m[feat["id"]] for dts, m in judged["boards"].items()
                 if latest in m[feat["id"]] and (dts in devices or is_sbc(data[latest]["boards"].get(dts, {})))]
        rec["boards"] = len(cells)
        rec["described"] = sum(1 for c in cells if c[latest]["level"] == "described")
        firsts = [since(c, tags) for c in cells]
        firsts = [f for f in firsts if f]
        rec["first_board"] = min(firsts, key=tags.index) if firsts else None
        out[feat["id"]] = rec
    return out


# the SoC in a root compatible, not an EVB's own (rockchip,rk3588-evb1-v10):
# rockchip,rk3588 -> rk3588; allwinner,sun50i-h616 -> h616
# amlogic,s922x -> s922x (the chip; a family-only board keeps its family)
SOC_COMPAT = re.compile(r"(?:rockchip,(rk\d{4}[a-z]*|px\d+)|allwinner,sun\d+i-([a-z]\d+[a-z]?)|amlogic,([sat]\d{3,4}[a-z]*\d*)|brcm,(bcm\d{4})|mediatek,(mt\d{4}[a-z]?)|ti,((?:am|j7)\d+[a-z0-9]*)|(?:fsl|nxp),((?:imx|ls|lx|s32[a-z])\d+[a-z0-9]*)|cix,(sky\d+)|qcom,((?:apq|msm|mdm|sdm|sda|sm|sc|sa|sar|qcs|qcm|qdu|qru|qrb|ipq|sdx|x1e|x1p)\d+[a-z0-9]*)|nvidia,(tegra\d+))")
# Not single-board computers, as the tree itself says (chassis-type); a
# tree without one counts as a board. Chromebooks, phones, tablets and the
# like. One that Armbian builds for (Pinebook Pro) is on the site all the
# same: build_boards keeps every tree an Armbian board is paired with.
NOT_SBC = {"handset", "tablet", "laptop", "convertible", "watch"}


def device_kind(board: dict) -> str | None:
    """Why a tree is a device, not a board, or None for a board. Its own
    chassis-type first; then, for older trees that do not set it, what every
    tree marked handset, tablet or laptop describes: a battery (simple-battery,
    or a smart battery), a built-in keyboard (a Chromebook's), a game
    controller (adc-joystick), or a screen made for it (a panel
    compatible under the device maker's own prefix). A dev board's generic
    edp-panel is not that."""
    if board.get("chassis") in NOT_SBC:
        return board["chassis"]
    roots = board.get("root_compatible") or []
    maker = roots[0].split(",", 1)[0] if roots and "," in roots[0] else None
    comps = {c for n in (board.get("nodes") or {}).values() if n.get("status", "okay") in ("okay", "ok")
             for c in n.get("compatible", [])}
    if comps & {"simple-battery", "sbs,sbs-battery"}:  # a battery, plain or smart
        return "battery"
    if comps & {"google,cros-ec-keyb", "microsoft,surface-sam"}:  # a laptop's own keyboard or its controller
        return "keyboard"
    if "hid-over-i2c" in comps:  # a built-in keyboard, touchpad or touchscreen
        return "input"
    if "simple-framebuffer" in comps or any(re.fullmatch(r"qcom,.*-wled", c) for c in comps):
        return "screen"  # a screen the bootloader lights, or its backlight
    if "adc-joystick" in comps:
        return "gamepad"
    if maker and any(c.startswith(maker + ",") and "panel" in c for c in comps):
        return "screen"
    return None


def is_sbc(board: dict) -> bool:
    return device_kind(board) is None


TRUSTED_TIERS = {"1", "1s", "1p", "u", "ua", "c", "m", "2", "override"}


def _unlinked_why(link: dict, uboot: dict, mainline: dict) -> dict:
    """Why an Armbian board has no mainline page: its own tree is not in
    mainline; or it boots a mainline tree U-Boot names that is not plainly
    this board (Renegade on rk3328-roc-cc); or nothing names one."""
    fdt = link.get("boot_fdt_file")
    if fdt:
        return {"kind": "own_tree", "tree": fdt}
    tree = (uboot or {}).get(str(link.get("bootconfig_seen") or ""))
    d = next((d for d in mainline if Path(d).stem == Path(tree).stem), None) if tree else None
    if d:
        return {"kind": "uboot_tree", "tree": tree}
    if tree:  # U-Boot (mainline's or Armbian's own) boots a tree mainline lacks
        return {"kind": "uboot_missing", "tree": tree.rsplit("/", 1)[-1] + ".dtb"}
    return {"kind": "none"}


def armbian_dt_features(root: Path, cache: Path, apt_index: Path, tags: list[str], data: dict,
                        armbian_by_dts: dict, feature_maps: dict, judged: dict, force: bool = False,
                        unpaired: list[dict] = ()) -> list[str]:
    """Judge each Armbian branch's own device tree, as its kernel package ships
    it, with the same feature maps, so a board page can set mainline beside
    Armbian current, edge and vendor. The boards of unpaired, which mainline
    has no tree for, are judged the same way, on Armbian's trees alone.
    Packages are fetched only when a version is not cached yet; any failure
    leaves that branch without the comparison."""
    from . import kernel as K
    from .armbian_kernels import build_package_cache, is_current, load, packages_index
    from .judge import covers, judge_feature, specific_roots

    warnings: list[str] = []
    try:
        pkgs = packages_index(apt_index)
    except Exception as ex:  # noqa: BLE001
        return [f"apt index unreadable for Armbian kernels ({type(ex).__name__})"]
    kcache = cache / "armbian"
    tree = {"ready": False}
    source_drivers = data[tags[-1]]["drivers"]

    def kernel_tree():
        # the latest release's Makefiles, for drivers without a device table
        if not tree["ready"]:
            try:
                K.checkout(root / "work/linux", tags[-1])
                tree["ready"] = True
            except Exception as ex:  # noqa: BLE001
                warnings.append(f"kernel tree unavailable for Kconfig lookups ({type(ex).__name__})")
                tree["ready"] = None
        return root / "work/linux" if tree["ready"] else None

    loaded: dict[str, dict | None] = {}
    claimed = specific_roots(root / "features")
    try:
        rtc_map = rtc_cells(root / "work/linux", tags[-1], data[tags[-1]]["drivers"], cache)
    except Exception as ex:  # noqa: BLE001 - without it, an RTC is judged by its PMIC as before
        warn(f"PMIC RTC cells not read ({type(ex).__name__}: {ex}); RTCs judged by their PMIC alone")
        rtc_map = {}
    # per package, each board tree with overlays of its own and their prefix
    own_ov: dict[str, set] = {}
    for dts, recs in armbian_by_dts.items():
        for rec in recs:
            if rec.get("board_overlays"):
                fdt = (rec.get("link") or {}).get("boot_fdt_file") or dts
                for v in rec["branches"].values():
                    if v.get("package"):
                        own_ov.setdefault(v["package"], set()).add((Path(fdt).stem, rec["board_overlays"]))

    def package(image: str | None, rec: dict) -> dict | None:
        """A kernel package's trees and drivers: the cached ones, or fetched."""
        if not image:
            return None
        if image not in loaded:
            info = pkgs.get(image)
            try:
                cached = kcache / f"{image}_{info['version']}.json.gz" if info else None
                ov = tuple(rec.get("overlays") or ())
                bov = tuple(sorted(own_ov.get(image, ())))
                have = load(kcache, image, info["version"]) if info and is_current(cached) else {}
                stale_ov = info and is_current(cached) and (tuple(have.get("overlays") or ()) != ov
                                                             or tuple(map(tuple, have.get("board_overlays") or ())) != bov)
                if info and (force or not is_current(cached) or stale_ov):
                    from .cli import VENDORS
                    build_package_cache(kcache, image, pkgs, kernel_tree(), source_drivers, tuple(VENDORS), force=True, overlays=ov,
                                        board_overlays=bov)
                loaded[image] = load(kcache, image, info["version"]) if info else None
            except Exception as ex:  # noqa: BLE001
                # a re-fetch that fails keeps the comparison on the copy we have
                stale = load(kcache, image, info["version"]) if info else None
                warnings.append(f"{image}: {type(ex).__name__}: {ex}" + ("; using the cached copy" if stale else ""))
                loaded[image] = stale
        return loaded[image]

    for dts, recs in armbian_by_dts.items():
        soc = next((s for s, fm in feature_maps.items()
                    if covers(fm["root_compatible"] if isinstance(fm["root_compatible"], list) else [fm["root_compatible"]],
                              data[tags[-1]]["boards"].get(dts, {"root_compatible": []}), claimed)), None)
        if soc is None:
            continue
        for rec in recs:
            for br, v in rec["branches"].items():
                pk = package(v.get("package"), rec)
                if not pk:
                    continue
                fdt = (rec.get("link") or {}).get("boot_fdt_file") or ""
                names = [Path(fdt).stem, Path(dts).stem] if fdt else [Path(dts).stem]
                name = next((n for n in names if n in pk["boards"]), None)
                if name is None:
                    continue
                board = pk["boards"][name]
                v["dtb"] = name + ".dtb"
                if board.get("overlays"):
                    v["overlays"] = board["overlays"]
                # mainline's node paths find nodes this tree labels otherwise
                paths = data[tags[-1]]["boards"].get(dts, {}).get("labels", {})
                results = {f["id"]: judge_feature(f, board, pk["drivers"], paths) for f in feature_maps[soc]["features"]}
                # a feature the plain tree leaves off that one of the board's
                # own overlays turns on (a DSI screen): described, with which
                own = {}
                for f in feature_maps[soc]["features"]:
                    if results[f["id"]]["level"] == "described":
                        continue
                    for name, var in sorted(board.get("variants", {}).items()):
                        r = judge_feature(f, {**board, "nodes": {**board["nodes"], **var["nodes"]},
                                              "labels": {**board["labels"], **var["labels"]}}, pk["drivers"], paths)
                        if r["level"] == "described":
                            results[f["id"]], own[f["id"]] = r, name
                            break
                if own:
                    v["by_overlay"] = own
                # an RTC that is a PMIC's cell needs its own driver too
                # (rk808-rtc): one this kernel does not build is partial
                r = results.get("rtc")
                if r and r["level"] == "described" and "platform" in pk and r.get("node") in board["nodes"]:
                    cells = [c for comp in board["nodes"][r["node"]]["compatible"] for c in rtc_map.get(comp, [])]
                    if cells and not set(cells) & set(pk["platform"]):
                        results["rtc"] = {"level": "partial", "problems": [{"kind": "nortc", "node": r["node"], "compatible": cells[0]}]}
                v["features"] = {fid: r["level"] for fid, r in results.items()}
                # Why each Partial is partial, as mainline's features carry it;
                # and where this tree lacks a feature mainline has, which node
                # it lacks and where mainline has it, so a reader can check.
                ml = judged[soc]["boards"].get(dts, {})
                # a mainline-based branch is held against mainline at its own
                # base release (current 6.18 against v6.18), not the latest
                base = v.get("mainline_tag") if v.get("mainline_tag") in tags else tags[-1]
                present = [t for t in tags if dts in data[t]["boards"]]
                if present and tags.index(present[0]) > tags.index(base):
                    base = present[0]  # a newer board, carried back: as it arrived
                problems = {}
                for fid, r in results.items():
                    if r["level"] == "partial" and r["problems"]:
                        problems[fid] = r["problems"]
                    elif r["level"] == "absent":
                        m = ml.get(fid, {}).get(base, {})
                        if m.get("level", "absent") == "absent":
                            continue  # mainline lacks it too: nothing to explain
                        node = m.get("node") or next((p["node"] for p in m.get("problems", []) if p["node"].startswith("/")), None)
                        if node:  # a board-level rule matched this node in mainline
                            problems[fid] = [{"kind": "nomatch", "node": node}]
                        else:
                            # only nodes mainline has: one it lacks too explains nothing
                            problems[fid] = [dict(p, path=paths[p["node"]]) for p in r["problems"]
                                             if p["kind"] == "missing" and p["node"] in paths]
                problems = {fid: ps for fid, ps in problems.items() if ps}
                if problems:
                    v["problems"] = problems

    # the boards mainline has no tree for
    for rec in unpaired:
        link = rec.get("link") or {}
        name = Path(link.get("boot_fdt_file") or (link.get("why") or {}).get("tree") or "").stem
        if not name:
            continue  # nothing says which tree is its own
        for br, v in rec["branches"].items():
            pk = package(v.get("package"), rec)
            board = pk["boards"].get(name) if pk else None
            if board is None:
                continue
            roots = board["root_compatible"]
            soc = next((s for s, fm in feature_maps.items()
                        if covers(fm["root_compatible"] if isinstance(fm["root_compatible"], list) else [fm["root_compatible"]],
                                  board, claimed)), None)
            v["dtb"] = name + ".dtb"
            if "compatible" not in rec or not v.get("vendor_kernel"):
                rec["compatible"] = roots
            if soc is None or soc == "other":
                continue  # no feature list for the chip
            rec["soc_family"], rec["soc"] = soc, soc_of(roots, soc)
            results = {f["id"]: judge_feature(f, board, pk["drivers"], {}) for f in feature_maps[soc]["features"]}
            v["features"] = {fid: r["level"] for fid, r in results.items()}
    return warnings


# the SoC a tree's file name starts with, in the kernel's way of naming them:
# sun60i-a733-cubie-a7z, mt7981b-glinet-gl-mt2500, rk3588-boardcon-em-v2
SOC_IN_NAME = re.compile(r"(?:sun\d+i-([a-z]\d+[a-z]?)|((?:rk|mt|sm|sdm|qcs|qcm|imx|bcm|sky)\d+[a-z]*))(?=-|$)")


def unpaired_state(unpaired: list[dict], support: dict, preview: dict | None, mainline: set[str]) -> None:
    """For each Armbian board mainline has no tree for, what mainline lacks:
    rec["mainline"] = {state, branch, on, lack, ready, next}. branch is the
    Armbian kernel nearest to mainline, on the features it has on, ready the
    release since which a mainline board with this SoC can have each feature,
    lack those of on that none has. state:
      ready    lacks its device tree only
      partly   and some features no mainline board with the SoC uses
      vendor   Armbian has the chip maker's kernel only, whose trees are
               written another way, so its features are not held against mainline
      nosoc    no mainline tree is named for the SoC. Not by the compatible: a
               vendor's kernel has its own (arm,sun60iw2p1 is the A733,
               mediatek,mt7981 mainline's mt7981b)
      generic  the site has no feature list for the SoC
      nodata   its tree was not found in Armbian's packages
    next: the linux-next tag that has its tree. mainline: the names of
    mainline's trees. rec["chip"] is the SoC of a board with no feature list,
    where its tree's name has it."""
    from .kernel import tag_key
    chips = {m.group() for n in mainline if (m := SOC_IN_NAME.match(n))}
    coming = {b["id"] for b in (preview or {}).get("new_boards", [])}
    for rec in unpaired:
        link = rec.get("link") or {}
        name = Path(link.get("boot_fdt_file") or (link.get("why") or {}).get("tree") or "").stem
        m: dict = {"state": "nodata"}
        rec["mainline"] = m
        if name in coming:
            m["next"] = preview["tag"]
        chip = SOC_IN_NAME.match(name)
        if chip and not rec.get("soc_family"):
            rec["chip"] = chip.group(1) or chip.group(2)
        if not rec.get("compatible"):
            continue
        judged = [b for b, v in rec["branches"].items() if v.get("features")]
        if not judged:
            m["state"] = "nosoc" if chip and chip.group() not in chips else "generic"
            continue
        # nearest to mainline: not the vendor's, then the newest kernel
        best = min(judged, key=lambda b: (bool(rec["branches"][b].get("vendor_kernel")),
                                          [-int(x) for x in re.findall(r"\d+", rec["branches"][b].get("kernel") or "0")[:3]]))
        m["branch"] = best
        have = support.get(rec["soc_family"], {})
        m["on"] = [f for f, l in rec["branches"][best]["features"].items() if l in ("described", "partial")]
        m["ready"] = {}
        for br in judged:
            for f in rec["branches"][br]["features"]:
                s = have.get(f) or {}
                if s.get("soc_dt") and s.get("driver"):
                    m["ready"][f] = max(s["soc_dt"], s["driver"], key=tag_key)
                elif s.get("described") and s.get("first_board"):  # a chip on the board, not in the SoC (an RTC)
                    m["ready"][f] = s["first_board"]
        m["lack"] = [f for f in m["on"] if f not in m["ready"]]
        m["state"] = "vendor" if rec["branches"][best].get("vendor_kernel") else "partly" if m["lack"] else "ready"


def next_preview(root: Path, latest: dict, boards: list[dict], feature_maps: dict) -> dict | None:
    """What the newest linux-next tag (scan_next, work/next) changes against
    the latest release: features whose level would move on boards already
    here, and boards that only next has. A preview: next drops things too."""
    import gzip
    from .judge import covers, judge_feature, specific_roots
    files = sorted((root / "work/next").glob("next-*.json.gz"))
    if not files:
        return None
    nxt = json.loads(gzip.decompress(files[-1].read_bytes()))
    claimed = specific_roots(root / "features")
    changes: dict[str, list[dict]] = {}
    for b in boards:
        dts = b["dts"].removeprefix("arch/arm64/boot/dts/")
        nb = nxt["boards"].get(dts)
        if not nb:
            continue
        nb = {**nb, "labels": {**latest["boards"].get(dts, {}).get("labels", {}), **nb["labels"]}}
        paths = latest["boards"].get(dts, {}).get("labels", {})
        for f in feature_maps[b["soc_family"]]["features"]:
            lvl = judge_feature(f, nb, nxt["drivers"], paths)["level"]
            if lvl != b["features"][f["id"]]["level"]:
                changes.setdefault(b["id"], []).append({"feature": f["id"], "from": b["features"][f["id"]]["level"], "to": lvl})
    new = []
    for dts, nb in sorted(nxt["boards"].items()):
        if dts in latest["boards"] or not is_sbc(nb):
            continue
        soc = next((s for s, fm in feature_maps.items() if fm["soc"] != "other" and covers(
            fm["root_compatible"] if isinstance(fm["root_compatible"], list) else [fm["root_compatible"]], nb, claimed)), None)
        new.append({"id": Path(dts).stem, "model": nb.get("model"), "soc_family": soc, "dts": dts})
    return {"tag": nxt["tag"], "boards": changes, "new_boards": new}


def build_boards(root: Path, cache: Path, armbian: Path, apt_index: Path, socs: list[str],
                 force_armbian: bool = False) -> dict:
    tags, data = load_cache(cache)
    latest = data[tags[-1]]
    if latest.get("schema", 1) < 2:
        raise RuntimeError("cache predates schema 2 (board model): run `python -m sbcml scan --force`")

    # Mainline side: judge every SoC feature map.
    feature_maps, judged = {}, {}
    for fpath in map_files(root):
        fm = yaml.safe_load(fpath.read_text())
        feature_maps[fm["soc"]] = fm
        judged[fm["soc"]] = judge_soc(cache, fpath)

    # Armbian side. Nothing here may stop the run: if armbian/build cannot be
    # read (Armbian changed its format) the previous Armbian data is kept and
    # dated, and if the apt index is missing the previous kernel versions are;
    # the kernel side still updates. Warnings go to stderr for the CI log.
    prev_path = root / "data/boards.json"
    prev = json.loads(prev_path.read_text()) if prev_path.exists() else None
    if prev:
        PREV_IMAGES.update({a["id"]: a["image"] for b in prev.get("boards", []) for a in b.get("armbian") or [] if a.get("image")})
        PREV_IMAGES.update({a["id"]: a["image"] for a in prev.get("armbian_only", []) if a.get("image")})
    warnings: list[str] = []
    armbian_by_dts: dict[str, list[dict]] = {}
    armbian_only: list[dict] = []
    armbian_source = None
    try:
        inv = board_inventory(armbian)
        armbian_source = armbian_commit(armbian)
    except Exception as ex:  # noqa: BLE001 - any failure here is "Armbian unreadable"
        inv = None
        warnings.append(f"armbian/build could not be read ({type(ex).__name__}: {ex}); keeping the previous Armbian data")
    try:
        kv = kernel_versions(apt_index)
    except Exception as ex:  # noqa: BLE001
        kv = {}
        warnings.append(f"Armbian apt index unreadable ({type(ex).__name__}); keeping previous kernel versions")
    if inv is not None:
        ov_path = root / "overrides.yaml"
        overrides = (yaml.safe_load(ov_path.read_text()) or {}) if ov_path.exists() else {}
        mainline_roots = {d: b["root_compatible"] for d, b in latest["boards"].items()}
        # U-Boot names the tree for boards whose file does not (tier u)
        defconfigs = {str(i["BOARD_TOP_LEVEL_VARS"].get("BOOTCONFIG") or "") for i in inv.values()} - {""}
        uboot, uw = uboot_default_trees(defconfigs, cache / "uboot-defconfigs.json")
        warnings += uw
        # a defconfig mainline U-Boot lacks: the tree Armbian's own patch names
        ua = armbian_uboot_trees(armbian, {c for c, t in uboot.items() if not t})
        links = match_boards(inv, mainline_roots, overrides, socs, uboot, ua)
        for board, link in links.items():
            rec = _armbian_record(board, inv[board], armbian, kv, tags)
            rec["link"] = {"tier": link["tier"], "boot_fdt_file": link["boot_fdt_file"]}
            # Every tier match.py makes is decided from Armbian's and U-Boot's
            # own data (see its docstring); the loose name match that once put
            # RK3399 and RK3566 boards on Orange Pi 5 trees is gone.
            trees = [d for d in (link.get("dts_all") or [link["dts"]] if link.get("dts") else [])]
            # one Armbian file can cover several mainline trees (tier c), the
            # boards among them if there are any; when all it covers is a
            # laptop or a handheld, Armbian builds for that (Pinebook Pro)
            # and it gets a page as a board does
            trees = [d for d in trees if is_sbc(latest["boards"].get(d, {}))] or trees
            if trees and link["tier"] in TRUSTED_TIERS:
                # each page judges its own copy against its own tree
                for d in trees:
                    armbian_by_dts.setdefault(d, []).append(copy.deepcopy(rec))
            else:
                # why it is on its own: never a bare "not in mainline"
                rec["link"]["why"] = _unlinked_why(link, {**ua, **{c: t for c, t in uboot.items() if t}}, mainline_roots)
                armbian_only.append(rec)
        # a board on a mainline page must not also be listed as having none
        both = {r["id"] for r in armbian_only} & {r["id"] for rs in armbian_by_dts.values() for r in rs}
        if both:
            warnings.append(f"linked and unlinked at once, dropped from the unlinked list: {', '.join(sorted(both))}")
            armbian_only = [r for r in armbian_only if r["id"] not in both]
    elif prev:
        for b in prev.get("boards", []):
            if b.get("armbian"):
                armbian_by_dts[b["dts"].removeprefix("arch/arm64/boot/dts/")] = b["armbian"]
        armbian_only = prev.get("armbian_only", [])
        kept = " (kept from the last successful read)"
        armbian_source = prev.get("sources", {}).get("armbian_build", "").removesuffix(kept) + kept
    if not kv and prev:  # keep the last known kernel per Armbian board and branch
        old = {(a["id"], br): v for b in prev.get("boards", []) for a in b.get("armbian", []) for br, v in a["branches"].items()}
        old.update({(a["id"], br): v for a in prev.get("armbian_only", []) for br, v in a["branches"].items()})
        for recs in list(armbian_by_dts.values()) + [armbian_only]:
            for a in recs:
                for br, v in a["branches"].items():
                    o = old.get((a["id"], br))
                    if o and not v.get("kernel"):
                        a["branches"][br] = o
    warnings += armbian_dt_features(root, cache, apt_index, tags, data, armbian_by_dts, feature_maps, judged,
                                    force=force_armbian, unpaired=armbian_only)
    # laptops and handhelds that Armbian builds for: on the site, see above
    devices = {d: kind for d in armbian_by_dts if (kind := device_kind(latest["boards"].get(d, {})))}
    # SoC nodes of a feature kind that no map names (spec.py): one line for
    # the run's page, each SoC's nodes in the log
    uncovered = _soc_spec(cache).get("uncovered") or {}
    if uncovered:
        warnings.append(f"{sum(map(len, uncovered.values()))} SoC nodes of a feature kind that no feature map names, "
                        f"in {len(uncovered)} maps ({', '.join(sorted(uncovered))}); see the build log")
        for soc, nodes in sorted(uncovered.items()):
            print(f"not in the {soc} map: {', '.join(nodes)}", file=sys.stderr)
    for w in warnings:
        warn(w)

    from .history import first_seen, load as load_history
    seen, history_complete = {}, {}
    for f in cache.glob("dts-history-*.json"):  # one per vendor directory
        vendor = f.stem.removeprefix("dts-history-")
        h, complete = load_history(f)
        seen.update({f"{vendor}/{n}": t for n, t in first_seen(h).items()})
        history_complete[vendor] = complete
    # KernelCI boot results for the boards its labs run; kept from last time
    # if the dashboard does not answer
    from . import kernelci
    try:
        kci = kernelci.pair(kernelci.fetch(), [Path(d).stem for d in latest["boards"]])
    except Exception as ex:  # noqa: BLE001
        warn(f"KernelCI not read ({type(ex).__name__}); keeping the last results")
        kci = {b["id"]: b["kernelci"] for b in (prev or {}).get("boards", []) if b.get("kernelci")}
    includes = _includes(cache)  # includes.py, kept apart from the scan
    # Armbian's device tree patches and where each stands (patches.py); the
    # last result stands if this run cannot read them
    if inv is not None:
        try:
            from .match import ARMBIAN_FAMILIES
            from .cli import VENDORS
            from .patches import update as patches_update
            patches_update(root, cache, armbian, {v: f for v, f in ARMBIAN_FAMILIES.items() if v in VENDORS}, tags)
        except Exception as ex:  # noqa: BLE001
            warn(f"Armbian patches not followed ({type(ex).__name__}: {ex}); keeping the last result")
        # and their patches to drivers, on the lists MAINTAINERS names
        try:
            from .patches import update_drivers
            update_drivers(root, cache, armbian, {v: f for v, f in ARMBIAN_FAMILIES.items() if v in VENDORS}, tags)
        except Exception as ex:  # noqa: BLE001
            warn(f"Armbian driver patches not followed ({type(ex).__name__}: {ex}); keeping the last result")
    patch_index = _patch_index(cache)
    # OpenWrt's devices that build a mainline board's tree (openwrt.py); the
    # last result stands if OpenWrt cannot be read this run
    try:
        from .openwrt import update as openwrt_update
        openwrt_update(root, cache, {Path(d).stem for d, b in latest["boards"].items() if is_sbc(b) or d in devices})
    except Exception as ex:  # noqa: BLE001
        warn(f"OpenWrt not read ({type(ex).__name__}: {ex}); keeping the last result")
    try:
        owrt = json.loads((cache / "openwrt.json").read_text())
    except (OSError, ValueError):
        owrt = {}
    # and the device tree patches of those targets, followed as Armbian's are
    try:
        from .openwrt import update_patches as openwrt_patches
        openwrt_patches(root, cache, tags)
    except Exception as ex:  # noqa: BLE001
        warn(f"OpenWrt patches not followed ({type(ex).__name__}: {ex}); keeping the last result")
    owrt_index = _patch_index(cache, "openwrt-patches.json")
    # and each of those trees as OpenWrt's kernel builds it, judged as
    # mainline's is (openwrt.judge)
    try:
        from .openwrt import update_judged
        stems = {Path(dts).stem: feature_maps[soc] for soc, res in judged.items() for dts in res["boards"]}
        update_judged(root, cache, owrt.get("boards", {}), {s: m for s, m in stems.items() if s in owrt.get("boards", {})})
    except Exception as ex:  # noqa: BLE001
        warn(f"OpenWrt trees not judged ({type(ex).__name__}: {ex}); keeping the last result")
    try:
        owrt_judged = json.loads((cache / "openwrt-judged.json").read_text())["boards"]
    except (OSError, ValueError, KeyError):
        owrt_judged = {}
    io = _soc_spec(cache).get("boards", {})  # spec.py: each board's interfaces
    # a vendor kernel's tree that several of the site's boards get (Radxa
    # Zero 3E and 3W both boot rk3566-radxa-zero3.dtb) describes the line,
    # not one board, so it shows no one board's hardware
    by_vendor_dtb: dict[tuple, set] = {}
    for d, recs in armbian_by_dts.items():
        for r in recs:
            for v in r.get("branches", {}).values():
                if v.get("vendor_kernel") and v.get("dtb"):
                    by_vendor_dtb.setdefault((v.get("package"), v["dtb"]), set()).add(d)
    shared_vendor = {k for k, ds in by_vendor_dtb.items() if len(ds) > 1}
    boards = []
    for soc, res in judged.items():
        fm = feature_maps[soc]
        for dts, matrix in sorted(res["boards"].items()):
            present = [t for t in tags if dts in data[t]["boards"]]
            if dts not in latest["boards"]:
                continue  # removed upstream; keep the site about current boards
            b = latest["boards"][dts]
            if not is_sbc(b) and dts not in devices:
                continue  # a phone, laptop, tablet or handheld (device_kind)
            # in mainline since: the first release with this file, older ones
            # from the listing of each release (history.py); without it, the
            # first scanned tag is only "this or earlier"
            first, exact = present[0], present[0] != tags[0]
            if present[0] == tags[0] and history_complete.get(dts.split("/")[0]):
                first, exact = seen.get(dts, tags[0]), True
            # the SoC compatible, not a Rockchip EVB's own (rockchip,rk3588-evb1-v10)
            # the last match: root compatibles go board -> chip -> family, and a
            # reference board's own name can look like a chip's (amlogic,s400)
            soc_exact = soc_of(b["root_compatible"], soc)
            feats = {}
            for f in fm["features"]:
                cells = matrix[f["id"]]
                cur = cells[tags[-1]]
                feats[f["id"]] = {"level": cur["level"], "since": since(cells, present),
                                  "changes": _changes(cells, present), "problems": cur["problems"]}
            boards.append({
                "id": Path(dts).stem, "model": b.get("model"), "soc": soc_exact, "soc_family": soc,
                "vendor": b["root_compatible"][0].split(",", 1)[0] if b["root_compatible"] else None,
                "compatible": b["root_compatible"],
                "dts": f"arch/arm64/boot/dts/{dts}", "dts_url": KERNEL_ORG.format(dts=dts, tag=tags[-1]),
                "first_tag": first, "first_tag_exact": exact, "features": feats,
                **({"device": devices[dts]} if dts in devices else {}),
                "peripherals": peripherals(dts, present, data),
                "armbian": sorted(armbian_by_dts.get(dts, []), key=lambda r: r["id"]),
                "coverage": coverage(feats, armbian_by_dts.get(dts, []), shared_vendor),
                **({"includes": includes[dts]} if dts in includes else {}),
                **({"patches": ps} if (ps := _board_patches(patch_index, includes.get(dts))) else {}),
                **({"openwrt_patches": ops} if (ops := _board_patches(owrt_index, includes.get(dts))) else {}),
                **({"openwrt": owrt["boards"][Path(dts).stem]} if Path(dts).stem in owrt.get("boards", {}) else {}),
                **({"openwrt_judged": owrt_judged[Path(dts).stem]} if Path(dts).stem in owrt_judged else {}),
                **({"io": io[dts]} if dts in io else {}),
                **({"kernelci": kci[Path(dts).stem]} if Path(dts).stem in kci else {}),
            })

    try:
        preview = next_preview(root, latest, boards, feature_maps)
    except Exception as ex:  # noqa: BLE001 - the preview is extra; the rest stands
        warn(f"linux-next preview not built ({type(ex).__name__}: {ex})")
        preview = None
    support = {soc: soc_support(fm, tags, data, judged[soc], devices) for soc, fm in feature_maps.items()}
    unpaired_state(armbian_only, support, preview, {Path(d).stem for d in latest["boards"]})
    return {
        "next": preview,
        "schema": SCHEMA,
        "generated": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "sources": {"kernel_tags": tags, "latest_tag": tags[-1], "armbian_build": armbian_source,
                    "armbian_apt": "apt.armbian.com " + apt_index.name},
        "levels": {l: {"described": "every node the feature needs is enabled and claimed by an in-tree driver",
                       "partial": "the feature's own node is enabled, but a node it needs is disabled or has no driver",
                       "disabled": "the SoC node exists but this board does not enable it",
                       "absent": "no such node in this release"}[l] for l in LEVELS},
        "features": {soc: [{**{k: f[k] for k in ("id", "name", "name_zh", "flags") if k in f},
                            "scope": f.get("scope") or ("board" if "board_node" in f else "soc")} for f in fm["features"]]
                     for soc, fm in feature_maps.items()},
        "socs": {soc: fm.get("title", soc.upper()) for soc, fm in feature_maps.items()},
        "soc_support": support,
        "lts": lts_branches(cache),
        "accel": {soc: accel_drivers(fm, data[tags[-1]], [b["dts"].removeprefix("arch/arm64/boot/dts/") for b in boards if b["soc_family"] == soc])
                  for soc, fm in feature_maps.items()},
        "mesa": _mesa(cache),
        "soc_spec": {k: v for k, v in _soc_spec(cache).items() if k not in ("boards", "uncovered")},
        "dtsi_users": _dtsi_users(cache, boards),
        "patches_meta": _patches_meta(cache),
        "openwrt_patches_meta": _patches_meta(cache, "openwrt-patches.json"),
        "releases": releases(boards, tags),
        "boards": sorted(boards, key=lambda r: (r["soc_family"], r["id"])),
        "armbian_only": sorted(armbian_only, key=lambda r: r["id"]),
        # written apart (data/driver-patches.json): the pages that load
        # boards.json in the browser do not need them
        "driver_patches": {"meta": _patches_meta(cache, "armbian-driver-patches.json"),
                           "boards": driver_patches(cache, data, tags[-1], armbian_by_dts)},
    }


# A vendor branch must describe at least this many features before "mainline
# covers Armbian" is said: with fewer, it shows too little of the hardware.
COVER_MIN = 5


def _level_at(changes: list, tag: str | None) -> str | None:
    """A feature's mainline level at a release, from its list of changes."""
    from .kernel import tag_key
    if not tag:
        return None
    level = None
    for t, lvl in changes:
        if tag_key(t) <= tag_key(tag):
            level = lvl
    return level


def coverage(feats: dict, records: list, shared_vendor: set | frozenset = frozenset()) -> dict:
    """Does mainline, at the latest release, describe every feature some
    Armbian branch describes for this board? Mainline describing more is not a
    difference. Held against two things, and which is said ("basis"):
      * "vendor": a vendor kernel's tree (at least COVER_MIN features), which
        shows what the board has; every branch counts;
      * "patches": else Armbian's mainline-based branches (mainline plus
        Armbian's patches): whether mainline has what those patches add; a
        feature mainline itself described at the branch's base release is
        not one of those.
    A vendor tree several boards share (shared_vendor: (package, dtb)) shows
    none of them and is left out.
    The check is device tree and driver, not Armbian's patches to driver code."""
    if not records:
        return {"state": "none"}  # not in Armbian at all
    every = [(br, v) for r in records for br, v in r.get("branches", {}).items() if v.get("features")]
    shared = any(v.get("vendor_kernel") and (v.get("package"), v.get("dtb")) in shared_vendor for _, v in every)
    branches = [(br, v) for br, v in every
                if not (v.get("vendor_kernel") and (v.get("package"), v.get("dtb")) in shared_vendor)]
    vendor = [v for _, v in branches if v.get("vendor_kernel")]
    why = None  # why not against a vendor tree: none, too thin, or one several boards share
    if vendor and max(sum(l == "described" for l in v["features"].values()) for v in vendor) >= COVER_MIN:
        basis = "vendor"
    else:
        why = "shared" if shared else "thin" if vendor else "none"
        branches = [(br, v) for br, v in branches if not v.get("vendor_kernel")]
        basis = "patches"
    if not branches:
        return {"state": "unknown", "why": "no_tree"}  # Armbian has the board but ships no tree to read
    missing: dict[str, list] = {}
    for br, v in branches:
        for fid, lvl in v["features"].items():
            if lvl != "described" or fid not in feats or feats[fid]["level"] == "described" or br in missing.get(fid, []):
                continue
            if basis == "patches" and _level_at(feats[fid].get("changes") or [], v.get("mainline_tag")) == "described":
                # mainline itself described it at the branch's base and has
                # since stopped (R4S's HDMI, disabled in v7.2: no connector):
                # not something Armbian's patches add
                continue
            missing.setdefault(fid, []).append(br)
    return {"state": "missing" if missing else "covers", "basis": basis, **({"no_vendor": why} if why else {}),
            "branches": sorted({br for br, _ in branches}),
            "missing": [{"feature": f, "branches": sorted(b)} for f, b in sorted(missing.items())]}


def _includes(cache: Path) -> dict:
    try:
        return json.loads((cache / "dts-includes.json").read_text()).get("boards", {})
    except (OSError, ValueError):
        return {}


def _files(tree: list) -> set:
    return {tree[0]}.union(*(_files(k) for k in tree[1]))


def _dtsi_users(cache: Path, boards: list) -> dict:
    """Each .dtsi -> the boards on the site whose tree includes it, directly or not."""
    out: dict[str, list] = {}
    for b in boards:
        for f in _files(b["includes"]) - {b["includes"][0]} if b.get("includes") else ():
            out.setdefault(f, []).append(b["id"])
    return {f: sorted(v) for f, v in sorted(out.items())}


ACCEL = ("gpu", "npu", "vdec", "venc")


def driver_name(path: str) -> str:
    """drivers/gpu/drm/panthor/panthor_drv.c -> panthor; drivers/accel/rocket/... -> rocket;
    drivers/media/platform/verisilicon/hantro_drv.c -> hantro."""
    parts = path.split("/")
    if parts[:3] == ["drivers", "gpu", "drm"] and len(parts) > 4:
        return parts[3]
    if parts[:2] == ["drivers", "accel"] and len(parts) > 3:
        return parts[2]
    if parts[:2] == ["drivers", "staging"] and len(parts) > 4:
        return parts[3]
    if parts[:3] == ["drivers", "media", "platform"] and len(parts) > 5:
        return parts[4]
    return parts[-1].removesuffix(".c").removesuffix("_drv").split("_")[0]


def accel_drivers(fm: dict, tagdata: dict, dts_list: list) -> dict:
    """GPU, NPU and video nodes of a SoC and the in-tree driver files that
    claim them at the newest release, from a board of the SoC."""
    b = next((tagdata["boards"][d] for d in dts_list if d in tagdata["boards"]), None)
    if not b:
        return {}
    out: dict[str, list] = {}
    for f in fm["features"]:
        if f["id"] not in ACCEL:
            continue
        sets = [f["requires"]] if "requires" in f else f.get("any_of", [])
        for s in sets:
            entry = s[0].split("|")[0]
            path = entry if entry.startswith("/") else b["labels"].get(entry)
            node = b["nodes"].get(path or "")
            if not node:
                continue
            c = next((c for c in node["compatible"] if c in tagdata["drivers"]), None)
            if c:
                files = tagdata["drivers"][c]
                out.setdefault(f["id"], []).append({"node": path, "compatible": c, "files": files,
                                                   "driver": driver_name(files[0])})
    return out


RELEASES = "https://www.kernel.org/releases.json"


def lts_branches(cache: Path) -> list[dict]:
    """The longterm kernels kernel.org still maintains, from its releases.json;
    the last list read (cache/kernel-releases.json) if it does not answer."""
    import urllib.request
    path = cache / "kernel-releases.json"
    try:
        req = urllib.request.Request(RELEASES, headers={"User-Agent": "sbc-mainline/1.0"})
        with urlopen(req, timeout=30) as r:
            rel = json.load(r)["releases"]
        out = [{"branch": ".".join(x["version"].split(".")[:2]), "version": x["version"], "date": x["released"].get("isodate")}
               for x in rel if x["moniker"] == "longterm" and not x["iseol"]]
        if not out:
            raise ValueError("no longterm kernels listed")
        path.write_text(json.dumps(out, indent=1) + "\n")
        return out
    except Exception as ex:  # noqa: BLE001 - the last list stands meanwhile
        warn(f"kernel.org releases not read ({type(ex).__name__}: {ex}); keeping the last list")
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            return []


def _mesa(cache: Path) -> dict:
    from .mesa import first_support, update
    return first_support(update(cache))


def _patches_meta(cache: Path, name: str = "armbian-patches.json") -> dict:
    try:
        d = json.loads((cache / name).read_text())
        return {k: d.get(k) for k in ("armbian", "openwrt", "release", "next")}
    except (OSError, ValueError):
        return {}


def rtc_cells(repo: Path, tag: str, drivers: dict[str, list], cache: Path) -> dict[str, list]:
    """A PMIC's compatible -> the platform name of its RTC cell, where the
    RTC is a cell of the PMIC's MFD driver (rockchip,rk808 -> rk808-rtc):
    the cell names with "rtc" in the MFD driver's files (and the files
    beside it sharing its prefix: rk8xx-i2c.c's cells are in rk8xx-core.c)
    that a driver under drivers/rtc declares MODULE_ALIAS("platform:...")
    for. Read from mainline's source at tag, kept by tag."""
    path = cache / "rtc-cells.json"
    try:
        have = json.loads(path.read_text())
        if have.get("tag") == tag:
            return have["cells"]
    except (OSError, ValueError):
        pass
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True).stdout
    from . import kernel as K
    K.fetch_tag(repo, tag)  # a run that scanned nothing new has not fetched it
    aliased = set(re.findall(r'MODULE_ALIAS\("platform:([^"]+)"\)', git("grep", "-h", "MODULE_ALIAS", tag, "--", "drivers/rtc/")))
    if not aliased:  # nothing read: never cache that as the answer
        raise RuntimeError(f"drivers/rtc at {tag} not readable")
    text: dict[str, str] = {}
    out: dict[str, list] = {}
    for comp, files in drivers.items():
        cells: set[str] = set()
        for f in files:
            if not f.startswith("drivers/mfd/"):
                continue
            prefix = re.split(r"[-_]", f.rsplit("/", 1)[-1])[0]
            for g in git("ls-tree", "--name-only", tag, "drivers/mfd/").split():
                if g.rsplit("/", 1)[-1].startswith(prefix):
                    if g not in text:
                        text[g] = git("show", f"{tag}:{g}")
                    cells |= set(re.findall(r'\.name\s*=\s*"([\w.-]*rtc[\w.-]*)"', text[g]))
        if cells & aliased:
            out[comp] = sorted(cells & aliased)
    path.write_text(json.dumps({"tag": tag, "cells": out}, indent=1, sort_keys=True) + "\n")
    return out


def driver_patches(cache: Path, data: dict, tag: str, armbian_by_dts: dict) -> dict[str, list]:
    """Per board, the Armbian patches of its own families' kernels that
    change the source of a driver its mainline tree enables a node for
    (the driver of a compatible, as the scan found it), each with the
    driver's directory it is grouped under; one row per patch and standing,
    naming every branch that carries it."""
    try:
        dp = json.loads((cache / "armbian-driver-patches.json").read_text())
    except (OSError, ValueError):
        return {}
    srcs = data[tag]["drivers"]
    out: dict[str, list] = {}
    for dts, recs in armbian_by_dts.items():
        b = data[tag]["boards"].get(dts)
        fams = {r.get("family") for r in recs} - {None}
        if not b or not fams:
            continue
        mine = {f for n in b["nodes"].values() if n.get("status") == "okay" for c in n["compatible"] for f in srcs.get(c, [])}
        rows: dict[tuple, dict] = {}
        for d, info in dp.get("dirs", {}).items():
            if not fams & set(info.get("families", [])):
                continue
            for p in info["patches"]:
                hit = sorted(set(p["files"]) & mine)
                if not hit:
                    continue
                st = p["status"]
                k = (p["subject"] or p.get("file"), st.get("where"), st.get("tag"), st.get("url"))
                row = rows.setdefault(k, {"subject": p["subject"], "file": p.get("file") or "", "dir": d,
                                          "group": hit[0].rsplit("/", 1)[0], "status": st, "branches": [], "files": p["files"],
                                          **({"new": p["new"]} if p.get("new") else {})})
                for br in info["branches"]:
                    label = f"{br} {info['kernel']}"
                    if label not in row["branches"]:
                        row["branches"].append(label)
        if rows:
            out[Path(dts).stem] = list(rows.values())
    return out


def _patch_index(cache: Path, name: str = "armbian-patches.json") -> dict[str, list]:
    """Each device tree file -> the patches (patches.py; Armbian's, or
    OpenWrt's with name openwrt-patches.json) touching it."""
    try:
        data = json.loads((cache / name).read_text())
    except (OSError, ValueError):
        return {}
    idx: dict[str, list] = {}
    for d, info in data.get("dirs", {}).items():
        for p in info["patches"]:
            rec = {"subject": p["subject"], "file": p.get("file") or "", "dir": d, "branches": info["branches"], "kernel": info["kernel"],
                   "status": p["status"], "files": p["files"]}
            for f in p["files"]:
                idx.setdefault(f, []).append(rec)
    return idx


def _board_patches(idx: dict, tree: list | None) -> list:
    """The patches touching any file of a board's device tree."""
    if not tree or not idx:
        return []
    # one row per patch and standing: the same patch in current and edge,
    # standing the same, is one row naming both branches
    rows: dict[tuple, dict] = {}
    for f in sorted(_files(tree)):
        for rec in idx.get(f, []):
            st = rec["status"]
            k = (rec["subject"] or rec.get("file"), st.get("where"), st.get("tag"), st.get("url"))
            # a patch with no mail header (OpenWrt's plain diffs) is known by its file name
            row = rows.setdefault(k, {"subject": rec["subject"], "file": rec.get("file", ""), "dir": rec["dir"],
                                      "status": st, "branches": [], "files": []})
            for br in rec["branches"]:
                label = f"{br} {rec['kernel']}"
                if label not in row["branches"]:
                    row["branches"].append(label)
            row["files"] = sorted(set(row["files"]) | set(rec["files"]))
    return list(rows.values())


def _soc_spec(cache: Path) -> dict:
    """cache/soc-spec.json (spec.py), with the release it was read at."""
    try:
        return json.loads((cache / "soc-spec.json").read_text())
    except (OSError, ValueError):
        return {}


def _content(d: dict) -> dict:
    return {k: v for k, v in d.items() if k != "generated"}


def write_boards(out: Path, data: dict) -> dict | None:
    """Write boards.json unless only the timestamp would change, so a daily run
    with nothing new leaves the file (and git) alone.  Returns the previous
    data when the content changed, None when it did not."""
    old = json.loads(out.read_text()) if out.exists() else None
    if old is not None and _content(old) == _content(data):
        return None
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=False) + "\n")
    return old or {}
