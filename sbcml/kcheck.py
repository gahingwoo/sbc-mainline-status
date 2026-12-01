"""Judge boards against what an unpacked Armbian kernel package actually built.

    python -m sbcml kcheck --image DIR --tag v7.3

A feature that is "described" against the source index but not against the
built kernel means: the DT enables it, the driver exists upstream, but this
kernel build leaves it out.  Boards that Armbian ships are marked.
"""

from __future__ import annotations

import gzip
import json
from collections import defaultdict
from pathlib import Path

from . import kernel as K
from .judge import covers, describe, judge_feature, load_features, specific_roots
from .kbuild import built_index


def dtb_diff(root: Path, d: dict, built: dict, dtb_dir: Path, armbian: dict[str, list[str]]) -> list[tuple]:
    """Per feature: mainline board DT vs the distro's compiled dtb of the same
    name, both judged against the same built kernel, so only DT differences
    show.  Catches distro patches adding features, and stale distro copies of
    a board dts dropping ones mainline has since gained."""
    from .fdt import parse_dtb
    from .judge import LEVELS

    out = []
    for fpath in sorted((root / "features").glob("*.yaml")):
        fm = load_features(fpath)
        roots = fm["root_compatible"]
        roots = [roots] if isinstance(roots, str) else roots
        for name, mb in sorted(d["boards"].items()):
            if not covers(roots, mb, specific_roots(root / "features")):
                continue
            f = dtb_dir / (Path(name).stem + ".dtb")
            if not f.exists():
                continue
            t = parse_dtb(f.read_bytes())
            ab = {"labels": t["labels"], "nodes": {p: n for p, n in t["nodes"].items() if n["compatible"]}}
            for feat in fm["features"]:
                a = judge_feature(feat, mb, built)["level"]
                b = judge_feature(feat, ab, built)["level"]
                if a != b:
                    worse = LEVELS.index(b) > LEVELS.index(a)
                    out.append((name, feat["name"], a, b, worse, armbian.get(name, [])))
    return out


def run_kcheck(root: Path, cache: Path, work: Path, image: Path, tag: str, dtb_dir: Path | None = None) -> int:
    d = json.loads(gzip.decompress((cache / f"{tag}.json.gz").read_bytes()))
    K.checkout(work / "linux", tag)  # Makefiles of the same release, for Kconfig lookups
    built = built_index(image, work / "linux", d["drivers"])

    armbian = {}
    am = root / "data/armbian-match.json"
    if am.exists():
        for b, r in json.loads(am.read_text())["boards"].items():
            if r.get("dts"):
                armbian.setdefault(r["dts"], []).append(b)

    gaps: dict[tuple, list[str]] = defaultdict(list)
    checked = 0
    for fpath in sorted((root / "features").glob("*.yaml")):
        fm = load_features(fpath)
        roots = fm["root_compatible"]
        roots = [roots] if isinstance(roots, str) else roots
        for name, board in d["boards"].items():
            if not covers(roots, board, specific_roots(root / "features")):
                continue
            for feat in fm["features"]:
                src = judge_feature(feat, board, d["drivers"])
                if src["level"] != "described":
                    continue
                checked += 1
                kb = judge_feature(feat, board, built)
                if kb["level"] != "described":
                    gaps[(fm["soc"], feat["name"], "; ".join(describe(p) for p in kb["problems"]))].append(name)

    print(f"{image.name}: {len(built)} compatibles built; {checked} described features checked against {tag}\n")
    if not gaps:
        print("every described feature has its drivers built")
    for (soc, feat, why), boards in sorted(gaps.items(), key=lambda kv: -len(kv[1])):
        arm = [f"{b} (Armbian: {', '.join(armbian[b])})" for b in boards if b in armbian]
        print(f"{soc}  {feat}: {why}")
        print(f"    {len(boards)} boards; Armbian ones: {', '.join(arm) or 'none'}")

    regressions = 0
    if dtb_dir:
        from .judge import LEVEL_ZH, _pad

        diffs = dtb_diff(root, d, built, dtb_dir, armbian)
        print(f"\ndistro dtbs vs mainline {tag}: {len(diffs)} feature differences")
        for name, feat, a, b, worse, arm in diffs:
            if not arm:
                continue
            tag_ = "  退步" if worse else ""
            print(f"  {Path(name).stem:34} {_pad(feat, 22)}主线 {_pad(LEVEL_ZH[a] or '空', 7)}→ 发行版 {_pad(LEVEL_ZH[b] or '空', 7)}{tag_}")
            regressions += worse
        other = sorted({Path(n).stem for n, _, _, _, _, arm in diffs if not arm})
        if other:
            print(f"  (also differs on boards not linked to an Armbian board: {', '.join(other)})")
    return 1 if gaps or regressions else 0
