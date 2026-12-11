"""Turn cached DTB scans + a feature map into per-board feature levels.

Only what the source says: "described" means the board's final DT enables
every required node and an in-tree driver claims it.  It does not mean the
feature works.
"""

from __future__ import annotations

import gzip
import json
import re
import unicodedata
from pathlib import Path

import yaml

from .kernel import tag_key

# Best first.  "absent" = the nodes do not exist in this tree at all.
LEVELS = ["described", "partial", "disabled", "absent"]
LEVEL_ZH = {"described": "已描述", "partial": "部分", "disabled": "未启用", "absent": ""}


def load_features(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


# Maps derived in CI for SoCs no map in features/ covers yet (derive.update):
# kept with the cache, so a new SoC gets its features with nobody writing one
DERIVED_MAPS = "cache/derived-maps"


def _based(f: Path) -> bool:
    """A map in features/ written as overrides on the derived one."""
    return re.search(r"(?m)^base: derived\s*$", f.read_text()) is not None


def map_files(root: Path) -> list[Path]:
    """Every feature map: the repository's, then the ones derived in CI. A
    map of overrides (base: derived) is used merged, as CI writes it; until
    CI has, its overrides alone."""
    derived = root / DERIVED_MAPS
    own = [f for f in sorted((root / "features").glob("*.yaml")) if not (_based(f) and (derived / f.name).exists())]
    return own + sorted(derived.glob("*.yaml"))


def map_path(root: Path, soc: str) -> Path:
    """A SoC's map file, wherever it lives (merged, for a map of overrides)."""
    p = root / "features" / f"{soc}.yaml"
    d = root / DERIVED_MAPS / f"{soc}.yaml"
    return p if p.exists() and not (_based(p) and d.exists()) else d


def load_cache(cache: Path) -> tuple[list[str], dict[str, dict]]:
    """Every scanned tag. A file made by other scan code is used, since
    dropping the tag would shift every "since" by a release, but it is a
    warning: scan re-extracts it on the next run that can fetch the tag."""
    from .fingerprint import scan_code
    from .log import warn
    data, stale = {}, []
    for f in cache.glob("v*.json.gz"):
        d = json.loads(gzip.decompress(f.read_bytes()))
        data[d["tag"]] = d
        if d.get("code") != scan_code():
            stale.append(d["tag"])
    if stale:
        warn(f"cache for {', '.join(sorted(stale, key=tag_key))} was made by other scan code; "
             "results use it until a rescan of those tags succeeds")
    tags = sorted(data, key=tag_key)
    # A board whose dts fails to compile in a release (a dtc or header problem
    # on our side, or upstream) is not a board that was removed: it keeps the
    # previous release's tree for that release, and that is a warning.
    carried = []
    for prev, tag in zip(tags, tags[1:]):
        for dts in data[tag].get("errors", {}):
            if dts not in data[tag]["boards"] and dts in data[prev]["boards"]:
                data[tag]["boards"][dts] = {**data[prev]["boards"][dts], "carried_from": data[prev]["boards"][dts].get("carried_from", prev)}
                carried.append(f"{dts} in {tag}")
    if carried:
        warn("failed to compile, previous release's tree used: " + "; ".join(carried))
    return tags, data


def _problem(kind: str, where: str, compatible: str | None = None) -> dict:
    """A machine-readable reason; describe() turns it into words.
    kind: missing (no such node) / disabled / nodriver (no in-tree driver claims it).
    where: the dtsi label, or the node path for board-level nodes."""
    p = {"kind": kind, "node": where}
    if compatible:
        p["compatible"] = compatible
    return p


PROBLEM_TEXT = {
    "en": {"missing": "{node}: no such node", "disabled": "{node}: not enabled",
           "nodriver": "{node}: no driver claims {compatible}", "nomatch": "nothing like mainline's {node}",
           "nortc": "{node}: this kernel does not build the PMIC's RTC driver ({compatible})",
           "elsewhere": "{node}: the board gives this PHY to another controller",
           "usb2only": "{node}: the board holds it to USB 2",
           "peripheral": "{node}: the board runs it as a USB device only",
           "nolink": "{node}: the board's sound card has no link to it"},
    "zh": {"missing": "{node}: 节点不存在", "disabled": "{node}: 未启用",
           "nodriver": "{node}: 没有驱动匹配 {compatible}", "nomatch": "没有和主线 {node} 对应的节点",
           "nortc": "{node}: 这个内核没有编 PMIC 的 RTC 驱动（{compatible}）",
           "elsewhere": "{node}: 这块板把这个 PHY 给了别的控制器",
           "usb2only": "{node}: 这块板把它限在 USB 2",
           "peripheral": "{node}: 这块板只把它当 USB 设备口用",
           "nolink": "{node}: 这块板的声卡没有连到它"},
}


# A vendor kernel's tree is not written the mainline way: a node it lacks,
# leaves disabled or gives no driver is often done by another node or driver
# there (video decode through Rockchip's MPP, say). Its Partial says the
# mainline description does not fit, not that the hardware does not work.
PROBLEM_TEXT_VENDOR = {
    "en": {"missing": "{node}: the vendor tree has no such node; the vendor kernel may describe this hardware another way",
           "disabled": "{node}: not enabled in the vendor tree; the vendor kernel may use another node for this",
           "nodriver": "{node}: no driver in the vendor kernel claims {compatible}; the vendor kernel may drive this hardware through another node",
           "nomatch": "the vendor tree has nothing like mainline's {node}",
           "nortc": "{node}: the vendor kernel does not build the PMIC's RTC driver ({compatible})"},
    "zh": {"missing": "{node}: vendor 设备树里没有这个节点，vendor 内核可能用别的方式描述这个硬件",
           "disabled": "{node}: vendor 设备树里没启用这个节点，vendor 内核可能用另一个节点做这件事",
           "nodriver": "{node}: vendor 内核里没有驱动匹配 {compatible}，vendor 内核可能通过另一个节点驱动这个硬件",
           "nomatch": "vendor 设备树里没有和主线 {node} 对应的节点",
           "nortc": "{node}: vendor 内核没有编 PMIC 的 RTC 驱动（{compatible}）"},
}


def describe(problem: dict, lang: str = "zh", vendor: bool = False) -> str:
    text = (PROBLEM_TEXT_VENDOR if vendor else PROBLEM_TEXT)[lang][problem["kind"]]
    text = text.format(**{"compatible": "", **problem})
    if problem.get("path"):  # where mainline has the node, to look for it in the other tree
        text += f"（主线里在 {problem['path']}）" if lang == "zh" else f" (mainline has it at {problem['path']})"
    return text


def _status(path: str, board: dict) -> str:
    """A node's status as the kernel sees it: a node under a disabled one is
    off too (of_platform_bus_create skips a disabled node and all below it;
    a bus controller that is off probes none of its children). AM62's
    csi-bridge has no status of its own under a disabled ticsi2rx."""
    nodes = board["nodes"]
    parts = path.split("/")
    for i in range(2, len(parts)):
        up = nodes.get("/".join(parts[:i]))
        if up and up["status"] != "okay":
            return up["status"]
    return nodes[path]["status"]


def _node_state(label: str, board: dict, drivers: dict, paths: dict | None = None,
                mainline: bool = False) -> tuple[str, dict | None]:
    """Return (state, problem) for one labelled node: ok / disabled / nodriver / missing.

    paths: label -> node path in the mainline tree of the same board. Another
    tree (Armbian's, a vendor kernel's) often labels the same node otherwise,
    e.g. combphy2_psq for mainline's combphy2 at /phy@fe840000; when the label
    is not there the node is looked up at mainline's path."""
    # "new|old" lists aliases for a label renamed between releases.
    names = label.split("|")
    label = names[0]
    # a derived map names an unlabelled node by its path
    path = next((n if n.startswith("/") else board["labels"][n] for n in names
                 if n.startswith("/") or n in board["labels"]), None)
    if (not path or path not in board["nodes"]) and paths:
        path = next((paths[n] for n in names if paths.get(n) in board["nodes"]), path)
    if (not path or path not in board["nodes"]) and paths:
        # a vendor tree may also hang it elsewhere (/phy@2b020000 where
        # mainline has /soc/phy@2b020000): the node of that name and unit
        # address, if the tree has exactly one
        for n in names:
            leaf = (paths.get(n) or "").rsplit("/", 1)[-1]
            if "@" in leaf:
                hits = [q for q in board["nodes"] if q.rsplit("/", 1)[-1] == leaf]
                if len(hits) == 1:
                    path = hits[0]
                    break
    if mainline and not path:
        # no mainline tree of this board has ever had it (judge_soc gives a
        # board the labels of every release) (judge_soc gives a board the
        # labels of every release): the chip lacks the part, as RK3566 has
        # no combphy0
        return "never", _problem("missing", label)
    if path not in board["nodes"]:
        return "missing", _problem("missing", label)
    node = board["nodes"][path]
    if _status(path, board) != "okay":
        return "disabled", _problem("disabled", label)
    if not any(c in drivers for c in node["compatible"]):
        return "nodriver", _problem("nodriver", label, node["compatible"][0])
    return "ok", None


def _wired_path(label: str, board: dict) -> str | None:
    return next((n if n.startswith("/") else board["labels"][n] for n in label.split("|")
                 if n.startswith("/") or n in board["labels"]), None)


def _wiring(labels: list[str], board: dict, usb3: bool, host: bool = False) -> tuple[str | None, set[int], list[dict]]:
    """What the board's own wiring says about this set, where its scan kept
    it (dts.wiring): a PHY the set needs that the board gives to another
    device and not to this one (RK3528's combphy, PCIe's on ArmSoM Sige1)
    is not this feature's on the board. For USB 3 that leaves no USB 3 there,
    and so does a controller the board holds to USB 2 (maximum-speed); for
    anything else that PHY is not needed (AM654 PCIe on one SerDes lane).
    Returns (level that overrides, indexes of needs to drop, problems)."""
    if not board.get("wired"):
        return None, set(), []
    nodes = board["nodes"]
    own = _wired_path(labels[0], board)
    if not own or own not in nodes:
        return None, set(), []
    if "dais" in nodes[own]:
        # a vendor sound card plays only through the DAIs its links name: a
        # board whose card has no link to the HDMI encoder has no HDMI audio
        # there (ODROID-Go Ultra's, Genio 700 SBC's)
        for l in labels[1:]:
            if _wired_path(l, board) not in nodes[own]["dais"]:
                return "absent", set(), [_problem("nolink", l)]
    # the controller, its inner core and its glue parents (a dwc3 in its glue)
    mine = [p for p in nodes if p == own or p.startswith(own + "/") or own.startswith(p.rstrip("/") + "/")]
    if usb3 and any(nodes[p].get("speed") for p in mine if p == own or p.startswith(own + "/")):
        return "absent", set(), [_problem("usb2only", labels[0])]
    if host and any(nodes[p].get("role") == "peripheral" for p in mine if p == own or p.startswith(own + "/")):
        # dr_mode "peripheral": a gadget port, no host (WolfVision PF5's DWC3)
        return "absent", set(), [_problem("peripheral", labels[0])]
    refs = {r for p in mine for r in nodes[p].get("phys", [])}
    used = {r for n in nodes.values() for r in n.get("phys", [])}
    drop, problems = set(), []
    for i, l in enumerate(labels[1:], 1):
        p = _wired_path(l, board)
        if refs and p in used and p not in refs:
            if usb3:
                return "absent", set(), [_problem("elsewhere", l)]
            drop.add(i)
    return None, drop, problems


def _judge_set(labels: list[str], board: dict, drivers: dict, paths: dict | None = None,
               mainline: bool = False, usb3: bool = False, host: bool = False) -> dict:
    """The first label is the feature's own node; the rest (VOP, PHYs, ...) are
    often shared with other features, so their being enabled says nothing
    about this one.  The primary node decides absent/disabled; only once it is
    enabled do the others decide described vs partial."""
    states = [_node_state(l, board, drivers, paths, mainline) for l in labels]
    if mainline and states[0][0] == "ok":
        over, drop, extra = _wiring(labels, board, usb3, host)
        if over:
            return {"level": over, "problems": extra}
        states = [s for i, s in enumerate(states) if i not in drop]
    primary = states[0][0]
    problems = [p for _, p in states if p]
    if primary in ("missing", "never"):
        return {"level": "absent", "problems": problems}
    if any(st == "never" for st, _ in states[1:]):
        # a part this board has never had: this set is not how it has the
        # feature (RK3566's host0 is USB 2 only, with no combphy0)
        return {"level": "absent", "problems": problems}
    if primary == "disabled":
        return {"level": "disabled", "problems": problems}
    level = "described" if all(s == "ok" for s, _ in states) else "partial"
    return {"level": level, "problems": problems}


def _judge_board_node(spec: dict, board: dict, drivers: dict) -> dict:
    c_re = re.compile(spec["compatible_re"]) if "compatible_re" in spec else None
    n_re = re.compile(spec["name_re"]) if "name_re" in spec else None
    best = {"level": "absent", "problems": []}
    # match: all (default) needs every pattern given; any, one of them. RTC
    # uses any: a node named rtc@, or a PMIC or RTC chip that is one under
    # another name (rk809's RTC lives in pmic@20, vendor trees say hym8563@51).
    want_all = spec.get("match", "all") != "any"
    # a node that matches but is not the thing (an RTC driver that keeps no
    # time: derive.clockless_rtcs)
    skip = set(spec.get("not_compatible", []))
    for path, node in board["nodes"].items():
        if skip and skip & set(node["compatible"]):
            continue
        name = path.rsplit("/", 1)[-1]
        hits = [r.search(name) is not None for r in [n_re] if r] + \
               [any(r.search(c) for c in node["compatible"]) for r in [c_re] if r]
        if not hits or not (all(hits) if want_all else any(hits)):
            continue
        if _status(path, board) != "okay":
            cand = {"level": "disabled", "problems": [_problem("disabled", path)]}
        elif any(c in drivers for c in node["compatible"]):
            return {"level": "described", "problems": [], "node": path}
        else:
            cand = {"level": "partial", "problems": [_problem("nodriver", path, node["compatible"][0])]}
        if LEVELS.index(cand["level"]) < LEVELS.index(best["level"]):
            best = cand
    return best


def judge_feature(feat: dict, board: dict, drivers: dict, paths: dict | None = None,
                  mainline: bool = False) -> dict:
    """mainline: board is a mainline tree with the labels of every release,
    so a label it lacks is a part the chip does not have (see _node_state);
    other trees (Armbian's, OpenWrt's) label nodes their own way."""
    usb3 = feat["id"].startswith("usb3")
    host = feat["id"].startswith("usb2")
    if "requires" in feat:
        return _judge_set(feat["requires"], board, drivers, paths, mainline, usb3, host)
    if "any_of" in feat:
        results = [_judge_set(s, board, drivers, paths, mainline, usb3, host) for s in feat["any_of"]]
        best = min(results, key=lambda r: LEVELS.index(r["level"]))
        wired = [r for r in results if r["level"] == "absent" and any(
            p["kind"] in ("usb2only", "elsewhere", "peripheral") for p in r["problems"])]
        if best["level"] == "disabled" and wired:
            # the board's own port is on and held from this (USB 2 only, its
            # PHY given to PCIe, a gadget port): a controller left off beside
            # it is one the board does not wire (Xperia tama's usb_2)
            return wired[0]
        return best
    if "board_node" in feat:
        return _judge_board_node(feat["board_node"], board, drivers)
    raise ValueError(f"feature {feat['id']}: needs requires, any_of or board_node")


def specific_roots(features_dir: Path) -> set[str]:
    """Root compatibles claimed by every SoC's own map (not the generic one)."""
    out: set[str] = set()
    for f in map_files(features_dir.parent):
        r = load_features(f)["root_compatible"]
        out |= set([r] if isinstance(r, str) else r) - {"*"}
    return out


def covers(roots: list[str], board: dict, claimed: set[str]) -> bool:
    """A map covers a board if the board's root compatible names one of its
    SoCs; the generic map ("*") covers the boards no SoC map does."""
    if "*" in roots:
        return not any(c in claimed for c in board["root_compatible"])
    return any(r in board["root_compatible"] for r in roots)


def judge_soc(cache: Path, features_path: Path) -> dict:
    fm = load_features(features_path)
    roots = fm["root_compatible"]
    roots = [roots] if isinstance(roots, str) else roots
    claimed = specific_roots(features_path.parent)
    tags, data = load_cache(cache)
    # Labels get renamed upstream (hdptxphy_hdmi0 -> hdptxphy0 in v6.15) while
    # the node path stays. Every label a board's DT has carried in any release,
    # newest first, is known for every release, so a rename needs no hand-made
    # alias and the feature maps need no maintenance when it happens.
    known: dict[str, dict[str, str]] = {}
    for tag in reversed(tags):
        for name, board in data[tag]["boards"].items():
            k = known.setdefault(name, {})
            for label, path in board["labels"].items():
                k.setdefault(label, path)
    boards: dict[str, dict] = {}
    for tag in tags:
        d = data[tag]
        for name, board in d["boards"].items():
            if not covers(roots, board, claimed):
                continue
            b = {**board, "labels": {**known[name], **board["labels"]}}
            m = boards.setdefault(name, {})
            for feat in fm["features"]:
                m.setdefault(feat["id"], {})[tag] = judge_feature(feat, b, d["drivers"], mainline=True)
    return {"tags": tags, "features": fm["features"], "boards": boards}


def since(per_tag: dict, tags: list[str]) -> str | None:
    """First tag from which the feature stays 'described' through the latest tag."""
    first = None
    for t in tags:
        r = per_tag.get(t)
        if r and r["level"] == "described":
            first = first or t
        else:
            first = None
    return first


def print_matrix(board: str, matrix: dict, features: list[dict], tags: list[str], changes_only: bool = True) -> None:
    present = [t for t in tags if any(t in v for v in matrix.values())]
    if changes_only:
        keep, prev = [], None
        for t in present:
            sig = tuple(matrix[f["id"]][t]["level"] for f in features)
            if sig != prev:
                keep.append(t)
            prev = sig
        if present and present[-1] not in keep:
            keep.append(present[-1])
        cols = keep
    else:
        cols = present
    w = max(_width(f["name"]) for f in features) + 2
    print(f"\n== {board}")
    print(_pad("", w) + "".join(_pad(t, 8) for t in cols) + "自")
    for f in features:
        row = matrix[f["id"]]
        cells = "".join(_pad((LEVEL_ZH[row[t]["level"]] or "·") if t in row else "", 8) for t in cols)
        flags = f.get("flags", [])
        flag = " [需固件]" if "needs_firmware" in flags else " [需用户态]" if "needs_userspace" in flags else ""
        latest = row.get(present[-1]) if present else None
        why = f"  ({'; '.join(describe(p) for p in latest['problems'])})" if latest and latest["level"] == "partial" else ""
        print(_pad(f["name"], w) + cells + _pad(since(row, present) or "", 7) + flag + why)


def _width(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)


def _pad(s: str, n: int) -> str:
    return s + " " * max(1, n - _width(s))
