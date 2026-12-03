"""Link Armbian boards to mainline board .dts files.

  tier 1   BOOT_FDT_FILE names a mainline dts (after normalising the vendor
           prefix and .dts/.dtb/no extension)
  tier 1s  same, after dropping a boot-media suffix (-spi, -sd, -emmc, ...):
           Armbian often points at a U-Boot-variant dtb, e.g. rock-4d-spi
  tier 1p  same board name under another SoC prefix of the same family,
           e.g. rk3588s-radxa-e52c vs rk3582-radxa-e52c (unique match only)
  tier u   U-Boot: the board's BOOTCONFIG defconfig in mainline U-Boot names
           its tree in CONFIG_DEFAULT_DEVICE_TREE (armbian.uboot_default_trees),
           and that tree's name is plainly the board's (names_agree): Armbian
           often reuses another board's U-Boot
  tier ua  the same, where the defconfig is not in mainline U-Boot but in one
           of Armbian's own U-Boot patches (armbian.armbian_uboot_trees)
  tier 2   name: Armbian vendor+board name vs the dts root compatible, only
           for boards with no BOOT_FDT_FILE, and only when the board's SoC is
           known and the same, every number in the board's name is in the
           tree's (orangepi4 is not rk3399-orangepi), and the best candidate
           is clearly ahead of the next (orangepi3b's v1.1 and v2.1 trees tie,
           so it links neither)
  override overrides.yaml, a fact a person stated (null = not in mainline)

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


# Armbian's arm64 families per kernel dts directory. A board is in scope by
# its family, not by its BOOT_FDT_FILE path: "rockchip" (rk3288) is 32-bit,
# and "d1" keeps its trees under allwinner/ but is RISC-V.
ARMBIAN_FAMILIES = {
    "rockchip": {"rockchip64", "rk35xx", "rockchip-rk3588"},
    "amlogic": {"meson-gxbb", "meson-gxl", "meson-g12a", "meson-g12b", "meson-sm1", "meson-axg", "meson-s4t7"},
    # one image for Pi 3, 4 and 5, on the Raspberry Pi kernel
    "broadcom": {"bcm2711"},
    # filogic: Banana Pi R4 and the like; genio: Radxa NIO 12L (mt7623 is 32-bit)
    "mediatek": {"filogic", "genio"},
    # k3: TI's own kernel (SK and EVM boards); k3-beagle: BeagleBoard's
    "ti": {"k3", "k3-beagle"},
    # NXP: i.MX 8M on mainline, LS1046A on NXP's QorIQ kernel (imx6, imx7d are 32-bit)
    "freescale": {"imx8m", "ls1046a"},
    # Qualcomm: Radxa Dragon Q6A, and handhelds and phones (left out as devices)
    "qcom": {"qcs6490", "sm8250", "sm8550", "qcom-abl"},
    "allwinner": {"sun50iw1", "sun50iw2", "sun50iw6", "sun50iw9", "sun50iw9-bpi",
                  "sun55iw3", "sun55iw3-syterkit", "sun60iw2"},
}
ARM64_FAMILIES = set().union(*ARMBIAN_FAMILIES.values())


def _in_scope(info: dict, socs: list[str]) -> bool:
    v = info["BOARD_TOP_LEVEL_VARS"]
    if "*" in socs:  # every arm64 board of the covered vendors
        return str(v.get("BOARDFAMILY", "")) in ARM64_FAMILIES
    hay = (str(v.get("BOOT_FDT_FILE", "")) + " " + str(info.get("BOARD_FILE_HARDWARE_DESC") or "")).lower()
    return any(s in hay for s in socs)


# a SoC as the dts file names start with it: rk3588, px30, sun50i-h616
SOC_RE = re.compile(r"(rk\d{4}[a-z]?|px\d+|sun\d+i-[a-z]\d+[a-z]?|meson-[a-z0-9]+|amlogic-[a-z0-9]+|bcm\d{4}|mt\d{4}[a-z]?|k3-[a-z]+\d+[a-z0-9]*|imx\d+[a-z0-9]*|fsl-l[sx]\d+[a-z]?|s32[a-z]\d+[a-z0-9]*|sky\d+|(?:apq|msm|mdm|sdm|sda|sm|sc|sa|sar|qcs|qcm|qdu|qru|qrb|ipq|sdx|x1e|x1p)\d+[a-z0-9]*|tegra\d+)")


def board_soc(v: dict) -> str | None:
    """The board's SoC as Armbian states it: BOOT_SOC, else the SoC suffix of
    its U-Boot defconfig (rock64-rk3328_defconfig)."""
    if v.get("BOOT_SOC"):
        return str(v["BOOT_SOC"]).lower()
    m = re.search(r"-(rk\d{4}[a-z]?|px\d+)_defconfig$", str(v.get("BOOTCONFIG") or ""))
    return m.group(1) if m else None


def names_agree(board: str, tree_stem: str) -> bool:
    """The board's own name and a tree's, SoC prefixes aside: every number in
    the board's name is in the tree's, and the two read alike. Armbian often
    builds a board with another board's U-Boot (Sige7S with CoolPi 4B's,
    Panther X2 with ROCK 3C's), so a U-Boot tree only counts when it is
    plainly this board's."""
    a = _norm(SOC_RE.sub("", board))
    b = _norm(SOC_RE.sub("", tree_stem, count=1))
    # the model codes must be the same, not merely alike: rock-5t is not
    # rock-5b, rock-2f is not rock-2a, rockpi-4b is not rock-pi-4a
    return model_codes(a) == model_codes(b) and SequenceMatcher(None, a, b).ratio() >= 0.8


def model_codes(name: str) -> list[str]:
    """The digit runs of a board name with the letter that follows each:
    rockpi4cplus -> [4c], nanopir2s -> [2s], rockpro64 -> [64]."""
    return re.findall(r"\d+[a-z]?", _norm(name))


def _uboot_tree(board: str, v: dict, uboot: dict | None, by_stem: dict[str, str]) -> str | None:
    tree = (uboot or {}).get(str(v.get("BOOTCONFIG") or ""))
    if not tree or _stem(tree) not in by_stem:
        return None
    stem = _norm(SOC_RE.sub("", _stem(tree), count=1))
    # the board's file name, or one of its product names beginning the tree's
    # (pine64so is "SoPine A64": sopine begins sopine-baseboard)
    if not (names_agree(board, _stem(tree)) or any(
            len(n) >= 5 and stem.startswith(n) and _codes_extend(model_codes(n), model_codes(stem))
            for n in chipless_names(v))):
        return None
    return by_stem[_stem(tree)]


CHIP_TAIL = re.compile(r"\s+\(?(?:[AHRST]\d{2,3}[A-Z]?|RK\d{4}[A-Z]?|S9\d{2}[A-Z]?|A311D|BCM\d{4})\)?$", re.I)


def chipless_names(v: dict) -> list[str]:
    """Product names that end in the chip, without it, and without the maker
    in front: "SoPine A64" -> sopine. Only these may begin a U-Boot tree's
    name; a board's file name may not (pine64 begins pine64-plus)."""
    vendor = _norm(str(v.get("BOARD_VENDOR") or ""))
    out = set()
    for p in re.split(r"[/,]", str(v.get("BOARD_NAME") or "")):
        q = CHIP_TAIL.sub("", p.strip())
        if q != p.strip() and q:
            n = _norm(q)
            out.add(n[len(vendor):] if vendor and n.startswith(vendor) and len(n) > len(vendor) else n)
    return sorted(out)


def product_names(board: str, v: dict) -> list[str]:
    """The products an Armbian board file covers, normalised. One file can
    cover several: "NanoPi R6/M6, NanoPC T6" -> nanopir6, nanopim6, nanopct6
    (a part with no letters of its own takes the first part's leading word)."""
    out = {_norm(board)}
    name = str(v.get("BOARD_NAME") or "").replace("+", " plus")  # R2S+ is R2S Plus, not R2S
    parts = [p.strip() for p in re.split(r"[/,]", name) if p.strip()]
    lead = re.match(r"[A-Za-z]+", parts[0]).group(0) if parts and re.match(r"[A-Za-z]+", parts[0]) else ""
    for i, p in enumerate(parts):
        if i and lead and not re.match(r"[A-Za-z]{3,}", p):
            p = f"{lead} {p}"
        out.add(_norm(p))
    vendor = _norm(str(v.get("BOARD_VENDOR") or ""))
    # with and without the maker in front (radxa-zero3 is zero3 too); a board
    # named after its maker (pine64) keeps its name
    stripped = {n[len(vendor):] for n in out if vendor and n.startswith(vendor) and len(n) > len(vendor)}
    return sorted({n for n in out | stripped if n})


def _family_trees(board: str, v: dict, mainline: dict[str, list[str]], vendors: dict[str, set[str]]) -> list[str]:
    """Tier c: every mainline tree of the same maker (and SoC, when known)
    whose model starts with one of the board's product names. Mainline often
    splits one product into trees per revision or variant: Orange Pi 3B into
    v1.1 and v2.1, Radxa ZERO 3 into 3E and 3W, NanoPi R4SE is
    nanopi-r4s-enterprise."""
    soc = board_soc(v)
    vendor = _norm(str(v.get("BOARD_VENDOR") or ""))
    if not vendor:
        return []
    makers = vendors.get(vendor, {vendor})
    names = [n for n in product_names(board, v) if len(n) >= 5 and re.search(r"\d", n)]
    cands = []  # (tree, its model names) of this maker and SoC
    for dts, root in mainline.items():
        stem = _stem(dts)
        m = SOC_RE.match(stem)
        if not root or not m or (soc and not same_soc(m.group(1), soc)):
            continue
        if not any(_norm(c.partition(",")[0]) in makers for c in root):
            continue
        models = [_norm(c.partition(",")[2]) for c in root if _norm(c.partition(",")[0]) in makers]
        models.append(_norm(SOC_RE.sub("", stem, count=1)).removeprefix(vendor))
        cands.append((dts, [md for md in models if md]))
    out = set()
    for n in names:
        # a tree named exactly this is the board (R2S is not also R2S Plus);
        # only when none is, every variant that starts with it (R6: R6S, R6C)
        exact = [dts for dts, mds in cands if n in mds]
        out |= set(exact or [dts for dts, mds in cands
                             if any(md.startswith(n) and _codes_extend(model_codes(n), model_codes(md)) for md in mds)])
    return sorted(out)


def _maker_line(v: dict, mainline: dict[str, list[str]]) -> list[str]:
    """Tier m: an image for a maker's whole line. A board file that names no
    tree and whose product name is itself a maker's compatible prefix
    ("Raspberry Pi" -> raspberrypi) covers that maker's trees in its family's
    vendor directory. Which of them the kernel package carries a dtb for is
    seen when each is judged."""
    fam = str(v.get("BOARDFAMILY") or "")
    vdir = next((d for d, fs in ARMBIAN_FAMILIES.items() if fam in fs), None)
    name = _norm(str(v.get("BOARD_NAME") or ""))
    if not vdir or len(name) < 5:
        return []
    return sorted(dts for dts, root in mainline.items()
                  if dts.startswith(vdir + "/") and root and _norm(root[0].partition(",")[0]) == name)


def _codes_extend(product: list[str], tree: list[str]) -> bool:
    """Each of the product's model codes begins the tree's: R6 covers R6S and
    R6C, 3B covers 3B v1.1, but 5T is not 5B."""
    return len(tree) >= len(product) and all(t.startswith(p) for p, t in zip(product, tree))


def maker_aliases(inv: dict, mainline: dict[str, list[str]], by_stem: dict[str, str]) -> dict[str, set[str]]:
    """Armbian's BOARD_VENDOR and the compatible's vendor prefix, as the
    boards Armbian points at by file name pair them (friendlyelec ~ friendlyarm),
    learned each run rather than listed."""
    pairs: dict[str, set[str]] = {}
    for b, info in inv.items():
        v = info["BOARD_TOP_LEVEL_VARS"]
        fdt = str(v.get("BOOT_FDT_FILE", "") or "").split('"')[0].strip()
        vendor = _norm(str(v.get("BOARD_VENDOR") or ""))
        d = by_stem.get(_stem(fdt)) if fdt else None
        if vendor and d and mainline.get(d):
            pairs.setdefault(vendor, {vendor}).add(_norm(mainline[d][0].partition(",")[0]))
    return pairs


def same_soc(a: str, b: str) -> bool:
    """rk3588s is an rk3588; rk3566 and rk3568 share board files and families."""
    a, b = a.lower().rstrip("s"), b.lower().rstrip("s")
    return a == b or {a, b} == {"rk3566", "rk3568"}


def _tier2(info: dict, mainline: dict[str, list[str]]) -> tuple[str | None, float]:
    v = info["BOARD_TOP_LEVEL_VARS"]
    soc = board_soc(v)
    if not soc:
        return None, 0.0
    vendor = _norm(str(v.get("BOARD_VENDOR", "")))
    cands = {_norm(info["BOARD"]), _norm(str(v.get("BOARD_NAME", "")))}
    cands |= {c[len(vendor):] for c in list(cands) if vendor and c.startswith(vendor)}
    digits = set(re.findall(r"\d+", _norm(info["BOARD"])))
    scored = []
    for dts, root in mainline.items():
        stem = _stem(dts)
        m = SOC_RE.match(stem)
        if not root or not m or not same_soc(m.group(1), soc):
            continue
        name = SOC_RE.sub("", stem, count=1)
        if not digits <= set(re.findall(r"\d+", name)):
            continue
        cvendor, _, model = root[0].partition(",")
        targets = {_norm(model), _norm(cvendor + model)}
        sc = max(SequenceMatcher(None, a, b).ratio() for a in cands if a for b in targets)
        if vendor and _norm(cvendor) != vendor:
            sc -= 0.2
        scored.append((sc, dts))
    scored.sort(reverse=True)
    if not scored:
        return None, 0.0
    best, runner = scored[0], (scored[1] if len(scored) > 1 else (0.0, None))
    if best[0] >= 0.8 and best[0] - runner[0] >= 0.05:
        return best[1], best[0]
    return None, best[0]


def match_boards(inv: dict, mainline: dict[str, list[str]], overrides: dict, socs: list[str],
                 uboot: dict[str, str | None] | None = None,
                 uboot_armbian: dict[str, str] | None = None) -> dict[str, dict]:
    by_stem = {_stem(d): d for d in mainline}
    prefixes = socs
    if "*" in socs:  # the SoC prefixes the mainline file names actually use
        prefixes = sorted({m.group(1) for d in mainline if (m := re.match(SOC_RE.pattern + "-", _stem(d)))})
    soc_re = re.compile(r"^(%s)-" % "|".join(sorted(map(re.escape, prefixes), key=len, reverse=True)))
    by_model: dict[str, list[str]] = {}
    for d in mainline:
        if soc_re.match(_stem(d)):
            by_model.setdefault(soc_re.sub("", _stem(d)), []).append(d)
    vendors = maker_aliases(inv, mainline, by_stem)
    out = {}
    for board, info in sorted(inv.items()):
        if not _in_scope(info, socs):
            continue
        v = info["BOARD_TOP_LEVEL_VARS"]
        # Armbian's own regex can swallow a trailing comment:
        #   rockchip/rk3588-nanopc-t6-lts.dtb" # As opposed to "rockchip/...
        fdt = str(v.get("BOOT_FDT_FILE", "") or "").split('"')[0].strip()
        # the board part of Armbian's file name; a chip name mainline never
        # uses (k3-am6232 for mainline's k3-am62) by the general pattern
        gen = re.match(SOC_RE.pattern + "-", _stem(fdt)) if fdt else None
        model = (soc_re.sub("", _stem(fdt)) if fdt and soc_re.match(_stem(fdt))
                 else _stem(fdt)[gen.end():] if gen else None)
        rec = {"board_name": v.get("BOARD_NAME"), "support": info["BOARD_SUPPORT_LEVEL"],
               "bootconfig_seen": v.get("BOOTCONFIG"),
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
        elif not fdt and (u := _uboot_tree(board, v, uboot, by_stem)):
            # only when the file names no tree: then U-Boot's default is the
            # tree the board boots with
            rec.update(dts=u, tier="u", bootconfig=v["BOOTCONFIG"])
        elif not fdt and (u := _uboot_tree(board, v, uboot_armbian, by_stem)):
            # the same, where the defconfig is Armbian's own (its U-Boot patch)
            rec.update(dts=u, tier="ua", bootconfig=v["BOOTCONFIG"])
        elif (fam := _family_trees(board, v, mainline, vendors)):
            rec.update(dts=fam[0], dts_all=fam, tier="c")
        elif not fdt and (line := _maker_line(v, mainline)):
            rec.update(dts=line[0], dts_all=line, tier="m")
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
    auto = {b: r["dts"] if r["tier"] in ("1", "1s", "1p", "u", "ua", "c", "2") else None for b, r in result.items()}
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
    from .armbian import uboot_default_trees
    defconfigs = {str(i["BOARD_TOP_LEVEL_VARS"].get("BOOTCONFIG") or "") for i in inv.values()} - {""}
    uboot, _ = uboot_default_trees(defconfigs, cache / "uboot-defconfigs.json")
    from .armbian import armbian_uboot_trees
    ua = armbian_uboot_trees(armbian, {c for c, t in uboot.items() if not t})
    result = match_boards(inv, mainline, overrides, socs, uboot, ua)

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
