"""Link Armbian boards to mainline board .dts files.

  tier 1   BOOT_FDT_FILE names a mainline dts (after normalising the vendor
           prefix and .dts/.dtb/no extension)
  tier 1s  same, after dropping a boot-media suffix (-spi, -sd, -emmc, ...):
           Armbian often points at a U-Boot-variant dtb, e.g. rock-4d-spi
  tier 1p  same board name under another SoC prefix of the same family,
           e.g. rk3588s-radxa-e52c vs rk3582-radxa-e52c (unique match only)
  tier 2   fuzzy: Armbian vendor+board name vs the dts root compatible, only
           for boards with no BOOT_FDT_FILE.  Written to the pending list;
           never trusted silently
  override overrides.yaml, confirmed by a human once (null = not in mainline)

Coverage is measured against calibration/armbian-match.yaml (hand-labelled
truth), and only over boards that really have a mainline dts — a board that
was never upstreamed is not a matching failure.
"""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from pathlib import Path

import yaml

from .armbian import armbian_commit, board_inventory
from .judge import load_cache

MEDIA_SUFFIX = re.compile(r"-(spi|sd|emmc|ufs|nvme|sata|mmc)$")


def _stem(fdt: str) -> str:
    return re.sub(r"\.(dtb|dts)$", "", fdt.rsplit("/", 1)[-1])


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


# Armbian's arm64 Rockchip families; "rockchip" and "rockchip-rv1106" are 32-bit.
ARM64_ROCKCHIP_FAMILIES = {"rockchip64", "rk35xx", "rockchip-rk3588"}


def _in_scope(info: dict, socs: list[str]) -> bool:
    v = info["BOARD_TOP_LEVEL_VARS"]
    if "*" in socs:  # every arm64 Rockchip board
        fdt = str(v.get("BOOT_FDT_FILE", "") or "")
        return fdt.startswith("rockchip/") or str(v.get("BOARDFAMILY", "")) in ARM64_ROCKCHIP_FAMILIES
    hay = (str(v.get("BOOT_FDT_FILE", "")) + " " + str(info.get("BOARD_FILE_HARDWARE_DESC") or "")).lower()
    return any(s in hay for s in socs)


def _tier2(info: dict, mainline: dict[str, list[str]]) -> tuple[str | None, float]:
    v = info["BOARD_TOP_LEVEL_VARS"]
    vendor = _norm(str(v.get("BOARD_VENDOR", "")))
    cands = {_norm(info["BOARD"]), _norm(str(v.get("BOARD_NAME", "")))}
    cands |= {c[len(vendor):] for c in list(cands) if vendor and c.startswith(vendor)}
    best, score = None, 0.0
    for dts, root in mainline.items():
        if not root:
            continue
        cvendor, _, model = root[0].partition(",")
        targets = {_norm(model), _norm(cvendor + model)}
        s = max(SequenceMatcher(None, a, b).ratio() for a in cands if a for b in targets)
        if vendor and _norm(cvendor) != vendor:
            s -= 0.2
        if s > score:
            best, score = dts, s
    return (best, score) if score >= 0.8 else (None, score)


def match_boards(inv: dict, mainline: dict[str, list[str]], overrides: dict, socs: list[str]) -> dict[str, dict]:
    by_stem = {_stem(d): d for d in mainline}
    prefixes = socs
    if "*" in socs:  # the SoC prefixes the mainline file names actually use
        prefixes = sorted({m.group(1) for d in mainline if (m := re.match(r"(rk\d{4}[a-z]*|px\d+)-", _stem(d)))})
    soc_re = re.compile(r"^(%s)-" % "|".join(sorted(map(re.escape, prefixes), key=len, reverse=True)))
    by_model: dict[str, list[str]] = {}
    for d in mainline:
        if soc_re.match(_stem(d)):
            by_model.setdefault(soc_re.sub("", _stem(d)), []).append(d)
    out = {}
    for board, info in sorted(inv.items()):
        if not _in_scope(info, socs):
            continue
        v = info["BOARD_TOP_LEVEL_VARS"]
        # Armbian's own regex can swallow a trailing comment:
        #   rockchip/rk3588-nanopc-t6-lts.dtb" # As opposed to "rockchip/...
        fdt = str(v.get("BOOT_FDT_FILE", "") or "").split('"')[0].strip()
        model = soc_re.sub("", _stem(fdt)) if fdt and soc_re.match(_stem(fdt)) else None
        rec = {"board_name": v.get("BOARD_NAME"), "support": info["BOARD_SUPPORT_LEVEL"],
               "branches": info["BOARD_POSSIBLE_BRANCHES"], "maintainers": info.get("BOARD_MAINTAINERS", []),
               "boot_fdt_file": fdt or None, "dts": None, "tier": None}
        if board in overrides:
            target = overrides[board]
            if target and target not in mainline:
                # Confirmed link to a dts newer than the scanned release: keep
                # it unlinked until a tag that has the file is scanned.
                rec.update(tier="override", pending=target, reason="override target not in this release yet")
            else:
                rec.update(dts=target, tier="override")
        elif fdt and _stem(fdt) in by_stem:
            rec.update(dts=by_stem[_stem(fdt)], tier="1")
        elif fdt and MEDIA_SUFFIX.sub("", _stem(fdt)) in by_stem:
            rec.update(dts=by_stem[MEDIA_SUFFIX.sub("", _stem(fdt))], tier="1s")
        elif model and len(by_model.get(model, [])) == 1:
            # Same board, other SoC name within the scope family, e.g. Armbian
            # rk3588s-radxa-e52c vs mainline rk3582-radxa-e52c.  Unique only.
            rec.update(dts=by_model[model][0], tier="1p")
        elif fdt:
            # Armbian names a dtb that mainline does not have: the board is not
            # upstream (or was renamed -> overrides.yaml).  Fuzzy matching here
            # links SoM variants on different carriers, e.g. cm5-rpi-cm4-io to
            # cm5-io, so don't.
            rec.update(tier="none", reason="BOOT_FDT_FILE not in mainline")
        else:
            dts, score = _tier2(info, mainline)
            if dts:
                rec.update(dts=dts, tier="2", score=round(score, 2))
            else:
                rec.update(tier="none", best_score=round(score, 2))
        out[board] = rec
    return out


def coverage(result: dict[str, dict], truth: dict) -> dict:
    """Auto (tier 1/1s/2) matching scored against hand-labelled truth."""
    auto = {b: r["dts"] if r["tier"] in ("1", "1s", "1p", "2") else None for b, r in result.items()}
    has_dts = [b for b, d in truth.items() if d]
    hit = [b for b in has_dts if auto.get(b) == truth[b]]
    wrong = [b for b in truth if auto.get(b) and auto[b] != truth[b]]
    unlabelled = sorted(set(result) - set(truth))
    return {"boards_with_mainline_dts": len(has_dts), "auto_matched_correctly": len(hit),
            "coverage": round(len(hit) / len(has_dts), 3) if has_dts else None,
            "missed": sorted(set(has_dts) - set(hit)), "wrong": sorted(wrong), "unlabelled": unlabelled}


def run_match(root: Path, cache: Path, armbian: Path) -> int:
    from .cli import SCOPES

    tags, data = load_cache(cache)
    if not tags:
        print("cache/ is empty: run `python -m sbcml scan` first")
        return 1
    latest = data[tags[-1]]
    mainline = {d: b["root_compatible"] for d, b in latest["boards"].items()}
    socs = [s for _, ss in SCOPES for s in ss]

    ov_path = root / "overrides.yaml"
    overrides = (yaml.safe_load(ov_path.read_text()) or {}) if ov_path.exists() else {}
    inv = board_inventory(armbian)
    result = match_boards(inv, mainline, overrides, socs)

    truth_path = root / "calibration/armbian-match.yaml"
    truth = (yaml.safe_load(truth_path.read_text()) or {}) if truth_path.exists() else {}
    cov = coverage(result, truth) if truth else None

    out = {"schema": 1, "kernel_tag": tags[-1], "armbian_commit": armbian_commit(armbian),
           "boards": result, "coverage": cov}
    (root / "data").mkdir(exist_ok=True)
    (root / "data/armbian-match.json").write_text(json.dumps(out, indent=1, ensure_ascii=False, sort_keys=True))

    print(f"Armbian {out['armbian_commit']}  vs  mainline {tags[-1]}  ({', '.join(socs)})\n")
    for b, r in result.items():
        sc = r.get("score", r.get("best_score"))
        extra = f"  score {sc}" if sc is not None else ""
        print(f"  {b:28} {r['support']:4} tier {r['tier']:8} {r['dts'] or '-':45} fdt={r['boot_fdt_file']}{extra}")
    linked = {r["dts"] for r in result.values() if r["dts"]}
    print("\n  mainline dts without an Armbian board:", ", ".join(sorted(set(mainline) - linked)) or "none")
    pending = [b for b, r in result.items() if r["tier"] == "2"]
    if pending:
        print("  tier-2 matches to confirm in overrides.yaml:", ", ".join(pending))
    if cov:
        print(f"\n  coverage: {cov['auto_matched_correctly']}/{cov['boards_with_mainline_dts']} = {cov['coverage']:.0%}"
              f"   wrong: {cov['wrong'] or 'none'}   missed: {cov['missed'] or 'none'}")
        if cov["unlabelled"]:
            print("  not in calibration/armbian-match.yaml yet:", ", ".join(cov["unlabelled"]))
    return 0
