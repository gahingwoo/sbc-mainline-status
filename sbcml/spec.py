"""A SoC's spec, read from the kernel's device trees.

Per SoC, from its boards' compiled trees at the newest release (CPU and
caches from the first; a node counts when some board of the SoC enables it):
CPU cores and their top frequency (each core's OPP table), caches, the GPU's
model, NPU cores, and how many of each feature the SoC has with, for PCIe,
lanes and generation. Every value names the node it came from. What the
kernel does not carry (process, memory, power, launch date) is not here.

Kept in cache/soc-spec.json with the release and this code's fingerprint;
recomputed when either changes.
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
import subprocess
from pathlib import Path

import yaml

from . import kernel as K
from .derive import SUPPORT, bindings_checkout, bindings_index, classify, compile_blob, tree_links

HERE = Path(__file__).parent


def _str(raw: bytes) -> str:
    return raw.rstrip(b"\0").split(b"\0")[0].decode("ascii", "replace")


def _u32(raw: bytes) -> int:
    return struct.unpack(">I", raw[:4])[0]


def _u64(raw: bytes) -> int:
    return struct.unpack(">Q", raw[:8])[0] if len(raw) >= 8 else _u32(raw)


def core_name(compatible: str) -> str:
    """arm,cortex-a76 -> Cortex-A76."""
    name = compatible.split(",", 1)[-1]
    return "-".join(p.upper() if re.fullmatch(r"[a-z]\d+\w*", p) else p.title() for p in name.split("-"))


def _kb(n: int) -> str:
    return f"{n // 1048576} MB" if n >= 1048576 and n % 1048576 == 0 else f"{n // 1024} KB"


def _group(caches) -> list:
    """One row per level, size and core: per-core L1, per-cluster L2, shared L3."""
    rows: dict[tuple, dict] = {}
    for c in caches:
        r = rows.setdefault((c["level"], c["size"], c["core"]), {**c, "count": 0})
        r["count"] += c["count"]
    return sorted(rows.values(), key=lambda c: (c["level"], -c["size"]))


# what is counted: the SoC's controllers, not board parts
COUNTED = {"hdmi", "hdmi_rx", "dp", "dsi", "npu", "vdec", "venc", "camera", "ethernet",
           "pcie", "sata", "usb3", "usb2", "usb_otg", "mmc", "ufs", "adc"}


# a CPU with no frequency table: what its tree points it to instead
FREQ_PROPS = ("performance-domains", "qcom,freq-domain", "clocks", "power-domains")


def freq_source(props: dict, nodes: dict, by_ph: dict) -> dict | None:
    """The first of a CPU's performance domain, frequency domain, clock or
    power domain, as written in its tree: the property and the compatible of
    the node it points to. PSCI power domains are idle states, not frequency,
    and are passed over."""
    for k in FREQ_PROPS:
        if k not in props or len(props[k]) < 4:
            continue
        q = by_ph.get(_u32(props[k]))
        while q and q != "/" and not nodes.get(q, {}).get("compatible"):
            q = q.rsplit("/", 1)[0] or "/"
        comp = (nodes.get(q, {}).get("compatible") or [None])[0] if q else None
        if comp and "psci" not in comp:
            return {"prop": k, "by": comp, "node": q}
    return None


def soc_spec(tree: dict, fm: dict, idx: dict, soc_paths: set, enabled: set | None = None) -> dict:
    """enabled: paths some board of this SoC enables. A shared .dtsi can carry
    a node the chip lacks (G12B's NPU on S922X), so only those count."""
    nodes = tree["nodes"]
    on = (lambda p: p in enabled) if enabled is not None else (lambda p: True)
    by_ph = {_u32(n["props"]["phandle"]): p for p, n in nodes.items() if "phandle" in n["props"]}
    labels = tree["labels"]

    def path(entry: str) -> str | None:
        e = entry.split("|")[0]
        return e if e.startswith("/") else labels.get(e)

    # CPUs: cores of one model and top frequency are one row
    cpus = sorted(p for p, n in nodes.items() if _str(n["props"].get("device_type", b"")) == "cpu" and n["compatible"])
    rows: dict[tuple, dict] = {}
    caches: dict[str, dict] = {}
    for p in cpus:
        n = nodes[p]
        mhz = None
        if "operating-points-v2" in n["props"]:
            table = by_ph.get(_u32(n["props"]["operating-points-v2"]))
            hz = [_u64(c["props"]["opp-hz"]) for q, c in nodes.items() if table and q.startswith(table + "/") and "opp-hz" in c["props"]]
            mhz = max(hz) // 1_000_000 if hz else None
        elif "operating-points" in n["props"]:  # v1: <kHz uV> pairs
            raw = n["props"]["operating-points"]
            khz = [int.from_bytes(raw[i:i + 4], "big") for i in range(0, len(raw) - 7, 8)]
            mhz = max(khz) // 1000 if khz else None
        key = (core_name(n["compatible"][0]), mhz)
        r = rows.setdefault(key, {"core": key[0], "count": 0, "max_mhz": mhz, "node": p})
        if mhz is None and "freq_by" not in r:
            r["freq_by"] = freq_source(n["props"], nodes, by_ph)
        r["count"] += 1
        for k, lvl in (("d-cache-size", "L1d"), ("i-cache-size", "L1i")):
            if k in n["props"]:
                caches.setdefault(f"{lvl}:{key[0]}", {"level": lvl, "size": _u32(n["props"][k]), "count": 0, "node": p, "core": key[0]})["count"] += 1
        nxt = by_ph.get(_u32(n["props"]["next-level-cache"])) if "next-level-cache" in n["props"] else None
        seen = set()
        while nxt and nxt not in seen:
            seen.add(nxt)
            c = nodes.get(nxt, {}).get("props", {})
            lvl = f"L{_u32(c['cache-level'])}" if "cache-level" in c else "L2"
            if "cache-size" in c:
                caches.setdefault(nxt, {"level": lvl, "size": _u32(c["cache-size"]), "count": 1, "node": nxt, "core": None})
            nxt = by_ph.get(_u32(c["next-level-cache"])) if "next-level-cache" in c else None

    # every kind of controller the SoC's tree has, enabled anywhere or not
    present = sorted({k for p in soc_paths if (n := nodes.get(p)) and "@" in p.rsplit("/", 1)[-1]
                      and "syscon" not in n["compatible"] and (k := classify(n["compatible"], idx, p))})
    # controllers of the SoC, by what their binding says they are
    kinds: dict[str, list[str]] = {}
    for p in sorted(soc_paths):
        n = nodes.get(p)
        if not n or not on(p) or "@" not in p.rsplit("/", 1)[-1]:
            continue
        if "syscon" in n["compatible"]:
            continue  # register blocks named after a unit (rk3576-npu-grf)
        k = classify(n["compatible"], idx, p)
        if k not in COUNTED or k == "usb2" and any("ohci" in c for c in n["compatible"]):
            continue  # OHCI is the EHCI's companion: one USB 2 port
        parent = p.rsplit("/", 1)[0]
        if any(parent == q or parent.startswith(q + "/") for q in kinds.get(k, [])):
            continue  # DWC3 inside its glue node, one controller
        kinds.setdefault(k, []).append(p)
    pcie = [{"node": p, "lanes": _u32(nodes[p]["props"]["num-lanes"]) if "num-lanes" in nodes[p]["props"] else None,
             "gen": _u32(nodes[p]["props"]["max-link-speed"]) if "max-link-speed" in nodes[p]["props"] else None}
            for p in kinds.get("pcie", [])]
    gpu = next(({"model": f["name"].removeprefix("GPU (").removesuffix(")"), "node": path(f["requires"][0]) if "requires" in f else None}
                for f in fm["features"] if f["id"] == "gpu" and "(" in f["name"]), None)
    npu = kinds.get("npu", [])
    return {"cpu": sorted(rows.values(), key=lambda r: -(r["max_mhz"] or 0)),
            "cache": _group(caches.values()),
            "gpu": gpu, "npu": {"cores": len(npu), "node": npu[0]} if npu else None,
            "count": {k: {"count": len(v), "nodes": v} for k, v in kinds.items() if k not in ("npu", "pcie")},
            "pcie": pcie, "present": present}


MODE_MBPS = [(r"^(rgmii|gmii|sgmii|1000base)", 1000), (r"^(rmii|mii)$", 100), (r"^2500base|^2500", 2500),
             (r"^(5gbase|5000)", 5000), (r"^(10gbase|xgmii|usxgmii|10gbase)", 10000)]


def board_io(tree: dict, idx: dict) -> dict:
    """What this board enables of PCIe, Ethernet and USB, with lanes and
    generation, PHY mode and speed, and USB 3 controllers held to USB 2 speed
    or to device mode (maximum-speed, dr_mode on the controller or its DWC3)."""
    nodes = tree["nodes"]
    by_ph = {_u32(n["props"]["phandle"]): p for p, n in nodes.items() if "phandle" in n["props"]}
    seen: dict[str, list] = {}
    io = {"pcie": [], "ethernet": [], "usb3": [], "usb2": []}
    for p in sorted(nodes):
        n = nodes[p]
        if n["status"] != "okay" or "@" not in p.rsplit("/", 1)[-1] or "syscon" in n["compatible"]:
            continue
        k = classify(n["compatible"], idx, p)
        if k not in io or k == "usb2" and any("ohci" in c for c in n["compatible"]):
            continue
        parent = p.rsplit("/", 1)[0]
        if any(parent == q or parent.startswith(q + "/") for q in seen.get(k, [])):
            continue
        seen.setdefault(k, []).append(p)
        pr = n["props"]
        if k == "pcie":
            io[k].append({"node": p, "lanes": _u32(pr["num-lanes"]) if "num-lanes" in pr else None,
                          "gen": _u32(pr["max-link-speed"]) if "max-link-speed" in pr else None})
        elif k == "ethernet":
            mode = _str(pr["phy-mode"]) if "phy-mode" in pr else None
            phy = nodes.get(by_ph.get(_u32(pr["phy-handle"]), ""), {}).get("props", {}) if "phy-handle" in pr else {}
            mbps = _u32(phy["max-speed"]) if "max-speed" in phy else _u32(pr["max-speed"]) if "max-speed" in pr else \
                next((v for r, v in MODE_MBPS if mode and re.search(r, mode)), None)
            io[k].append({"node": p, "mode": mode, "mbps": mbps})
        else:
            # the glue node and the DWC3 inside it: properties sit on either
            kids = [n] + [c for q, c in nodes.items() if q.startswith(p + "/")]
            get = lambda name: next((_str(c["props"][name]) for c in kids if name in c["props"]), None)
            io[k].append({"node": p, "speed": get("maximum-speed"), "role": get("dr_mode")})
    return io


def not_covered(fm: dict, trees: list, idx: dict, common: set, enabled: set) -> list[str]:
    """The SoC's own nodes of a feature kind (a GPU, an NPU, a PCIe or MMC
    controller...) that some board enables and that no feature of its map
    names, as "label (kind)": what a map has yet to say."""
    named: set[str] = set()
    for f in fm["features"]:
        for s in [f["requires"]] if "requires" in f else f.get("any_of", []):
            for e in s:
                for lab in e.split("|"):
                    named |= {lab} if lab.startswith("/") else {t["labels"][lab] for _, t in trees if lab in t["labels"]}
    # a kind the map judges by a board-level rule (SPI flash by its chip)
    by_rule = {f["id"] for f in fm["features"] if "board_node" in f}
    nodes = trees[0][1]["nodes"]
    inv = {}
    for lab, p in trees[0][1]["labels"].items():
        inv.setdefault(p, lab)
    out = []
    for p in sorted(common & enabled):
        n = nodes.get(p)
        if not n or not n["compatible"] or "@" not in p.rsplit("/", 1)[-1]:
            continue  # nodes with no address (cpus, psci, timer, sound cards) are not SoC blocks
        if re.search(r"/(i2c|rsb|spi)@[^/]*/", p):
            continue  # a chip on a bus (the AXP PMIC's ADC): the board's, not the SoC's
        kind = classify(n["compatible"], idx, p)
        # a map may name the glue node or the controller inside it (DWC3)
        if kind and kind not in SUPPORT and kind not in by_rule and not any(p == q or p.startswith(q + "/") or q.startswith(p + "/") for q in named):
            out.append(f"{inv.get(p, p)} ({kind})")
    return out


def code() -> str:
    """This code, the reader it uses, and the feature maps it groups boards by:
    a map added or changed is a reason to read again."""
    h = hashlib.sha256((HERE / "spec.py").read_bytes() + (HERE / "derive.py").read_bytes())
    from .judge import map_files
    for f in map_files(HERE.parent):
        h.update(f.name.encode() + f.read_bytes())
    return h.hexdigest()[:12]


def update(root: Path, cache: Path) -> None:
    """cache/soc-spec.json for the newest release, unless it is current."""
    from .build import is_sbc, soc_of
    from .judge import covers, load_cache, map_files, specific_roots
    out = cache / "soc-spec.json"
    tags, data = load_cache(cache)
    tag = tags[-1]
    # the laptops and handhelds on the site (build.py): their interfaces too,
    # from the last boards.json, so a new one has them at the next run
    try:
        devices = sorted(b["dts"].removeprefix("arch/arm64/boot/dts/")
                         for b in json.loads((root / "data/boards.json").read_text())["boards"] if b.get("device"))
    except (OSError, ValueError, KeyError):
        devices = []
    try:
        have = json.loads(out.read_text())
        if have.get("tag") == tag and have.get("code") == code() and have.get("devices", []) == devices:
            return
    except (OSError, ValueError):
        pass
    K.checkout(root / "work/linux", tag)
    idx = bindings_index(bindings_checkout(root / "work/bindings", tag))
    claimed = specific_roots(root / "features")
    socs: dict[str, dict] = {}
    io_all: dict[str, dict] = {}
    uncovered: dict[str, list] = {}
    for f in map_files(root):
        fm = yaml.safe_load(f.read_text())
        if fm["soc"] == "other":
            continue
        roots = fm["root_compatible"] if isinstance(fm["root_compatible"], list) else [fm["root_compatible"]]
        # one spec per SoC, not per family: RK3588S and RK3582 have less than RK3588
        by_soc: dict[str, list] = {}
        for d, b in sorted(data[tag]["boards"].items()):
            if covers(roots, b, claimed) and is_sbc(b):
                by_soc.setdefault(soc_of(b["root_compatible"], fm["soc"]), []).append(d)
        out_f = socs.setdefault(fm["soc"], {})
        for soc, boards in sorted(by_soc.items()):
            trees = []
            for dts in boards:
                try:
                    trees.append((dts, tree_links(compile_blob(root / "work/linux", root / "work/linux/arch/arm64/boot/dts" / dts))))
                except subprocess.CalledProcessError:
                    continue
            if trees:
                enabled = {p for _, t in trees for p, n in t["nodes"].items() if n["status"] == "okay"}
                # the SoC's own nodes: those every board of it has (all of
                # them when there is one board; board parts are then left out
                # by having no unit address or a kind not counted)
                common = set.intersection(*(set(t["nodes"]) for _, t in trees))
                out_f[soc] = {"board": trees[0][0], "boards": len(trees), **soc_spec(trees[0][1], fm, idx, common, enabled)}
                for dts, tr in trees:
                    io_all[dts] = board_io(tr, idx)
                if (u := not_covered(fm, trees, idx, common, enabled)):
                    uncovered.setdefault(fm["soc"], []).extend(x for x in u if x not in uncovered.get(fm["soc"], []))
    # apart from the boards: a laptop's tree is no measure of its SoC
    for dts in devices:
        if dts in data[tag]["boards"]:
            try:
                io_all[dts] = board_io(tree_links(compile_blob(root / "work/linux", root / "work/linux/arch/arm64/boot/dts" / dts)), idx)
            except subprocess.CalledProcessError:
                continue
    out.write_text(json.dumps({"tag": tag, "code": code(), "devices": devices, "socs": socs, "boards": io_all, "uncovered": uncovered}, indent=1, sort_keys=True) + "\n")
