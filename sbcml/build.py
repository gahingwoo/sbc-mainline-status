"""Generate data/boards.json — the one file pages and outside users read.

One record per mainline board .dts in scope, plus the Armbian boards in
scope that have no mainline dts.  The format is versioned ("schema"); bump
it on any incompatible change so consumers can refuse what they don't know.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import yaml

from .armbian import armbian_commit, board_inventory, family_branches, kernel_versions
from .judge import LEVELS, judge_soc, load_cache, since
from .match import match_boards

SCHEMA = 1
KERNEL_ORG = "https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/tree/arch/arm64/boot/dts/{dts}?h={tag}"
ARMBIAN_PAGE = "https://armbian.com/boards/{board}"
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


def _armbian_record(board: str, info: dict, armbian: Path, kv: dict, tags: list[str]) -> dict:
    v = info["BOARD_TOP_LEVEL_VARS"]
    fam = family_branches(armbian, str(v.get("BOARDFAMILY", "")))
    branches = {}
    for br in info["BOARD_POSSIBLE_BRANCHES"]:
        f = fam.get(br, {})
        lf = f.get("LINUXFAMILY")
        pkg = f"linux-image-{br}-{lf}" if lf else None
        apt = kv.get(pkg) if pkg else None
        kernel = apt["kernel"] if apt else None
        mm = ".".join(kernel.split(".")[:2]).split("-")[0] if kernel else f.get("KERNEL_MAJOR_MINOR")
        rec = {"package": pkg, "kernel": kernel, "armbian_version": apt["armbian"] if apt else None,
               "kernel_major_minor": mm,
               # current/edge are mainline + patches: point at the matching mainline column
               "mainline_tag": f"v{mm}" if br != "vendor" and mm and f"v{mm}" in tags else None,
               "vendor_kernel": br in ("vendor", "legacy")}
        if apt is None:
            rec["note"] = "no package found in the Armbian apt index"
        elif f.get("KERNEL_MAJOR_MINOR") and f["KERNEL_MAJOR_MINOR"] != mm:
            rec["note"] = f"armbian/build checkout says {f['KERNEL_MAJOR_MINOR']}, apt has {mm}: checkout is stale"
        branches[br] = rec
    return {"id": board, "name": v.get("BOARD_NAME"), "vendor": v.get("BOARD_VENDOR"),
            "support": SUPPORT.get(info["BOARD_SUPPORT_LEVEL"], info["BOARD_SUPPORT_LEVEL"]),
            "maintainers": info.get("BOARD_MAINTAINERS", []), "page": ARMBIAN_PAGE.format(board=board),
            "branches": branches}


def build_boards(root: Path, cache: Path, armbian: Path, apt_index: Path, socs: list[str]) -> dict:
    tags, data = load_cache(cache)
    latest = data[tags[-1]]
    if latest.get("schema", 1) < 2:
        raise RuntimeError("cache predates schema 2 (board model): run `python -m sbcml scan --force`")

    # Mainline side: judge every SoC feature map.
    feature_maps, judged = {}, {}
    for fpath in sorted((root / "features").glob("*.yaml")):
        fm = yaml.safe_load(fpath.read_text())
        feature_maps[fm["soc"]] = fm
        judged[fm["soc"]] = judge_soc(cache, fpath)

    # Armbian side.
    inv = board_inventory(armbian)
    kv = kernel_versions(apt_index)
    ov_path = root / "overrides.yaml"
    overrides = (yaml.safe_load(ov_path.read_text()) or {}) if ov_path.exists() else {}
    mainline_roots = {d: b["root_compatible"] for d, b in latest["boards"].items()}
    links = match_boards(inv, mainline_roots, overrides, socs)
    armbian_by_dts: dict[str, list[dict]] = {}
    armbian_only = []
    for board, link in links.items():
        rec = _armbian_record(board, inv[board], armbian, kv, tags)
        rec["link"] = {"tier": link["tier"], "boot_fdt_file": link["boot_fdt_file"]}
        if link.get("dts"):
            armbian_by_dts.setdefault(link["dts"], []).append(rec)
        else:
            armbian_only.append(rec)

    boards = []
    for soc, res in judged.items():
        fm = feature_maps[soc]
        for dts, matrix in sorted(res["boards"].items()):
            present = [t for t in tags if dts in data[t]["boards"]]
            if dts not in latest["boards"]:
                continue  # removed upstream; keep the site about current boards
            b = latest["boards"][dts]
            # the SoC compatible, not a Rockchip EVB's own (rockchip,rk3588-evb1-v10)
            soc_exact = next((c.split(",", 1)[1] for c in b["root_compatible"] if re.fullmatch(r"rockchip,rk\d{4}[a-z]?", c)), soc)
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
                "first_tag": present[0], "features": feats,
                "armbian": sorted(armbian_by_dts.get(dts, []), key=lambda r: r["id"]),
            })

    return {
        "schema": SCHEMA,
        "generated": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "sources": {"kernel_tags": tags, "latest_tag": tags[-1], "armbian_build": armbian_commit(armbian),
                    "armbian_apt": "apt.armbian.com " + apt_index.name},
        "levels": {l: {"described": "every node the feature needs is enabled and claimed by an in-tree driver",
                       "partial": "the feature's own node is enabled, but a node it needs is disabled or has no driver",
                       "disabled": "the SoC node exists but this board does not enable it",
                       "absent": "no such node in this release"}[l] for l in LEVELS},
        "features": {soc: [{k: f[k] for k in ("id", "name", "name_zh", "flags") if k in f} for f in fm["features"]]
                     for soc, fm in feature_maps.items()},
        "boards": sorted(boards, key=lambda r: (r["soc_family"], r["id"])),
        "armbian_only": sorted(armbian_only, key=lambda r: r["id"]),
    }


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
