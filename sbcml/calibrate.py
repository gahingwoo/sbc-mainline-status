"""M0 accuracy gate: compare judgements with hand-tested results.

calibration/<soc>.yaml lists, per board, the mainline kernel tag that was
actually booted and what was observed per feature:

    rockchip/rk3576-rock-4d.dts:
      kernel: v7.3
      results:
        hdmi: works      # works | broken | absent (board has no such hardware)
        npu: untested    # untested lines are ignored

Scoring: "described" predicts works, anything else predicts not-works.
"absent" hardware is right when we left the cell blank or disabled.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from .judge import LEVEL_ZH, describe, judge_soc


def _agrees(level: str, observed: str) -> bool:
    if observed == "works":
        return level == "described"
    if observed == "broken":
        return level != "described"
    if observed == "absent":
        return level in ("absent", "disabled")
    raise ValueError(f"unknown observation {observed!r}")


def run_calibrate(root: Path, cache: Path, soc: str) -> int:
    path = root / "calibration" / f"{soc}.yaml"
    truth = yaml.safe_load(path.read_text()) or {}
    res = judge_soc(cache, root / "features" / f"{soc}.yaml")
    names = {f["id"]: f["name"] for f in res["features"]}

    total = agree = 0
    for board, spec in truth.items():
        tag = spec["kernel"]
        matrix = res["boards"].get(board)
        if matrix is None:
            print(f"{board}: not in cache")
            continue
        print(f"\n== {board} @ {tag}")
        for fid, observed in (spec.get("results") or {}).items():
            if observed in (None, "untested"):
                continue
            if fid not in matrix:
                print(f"  ?? unknown feature id {fid}")
                continue
            cell = matrix[fid].get(tag)
            if cell is None:
                print(f"  ?? {tag} not scanned")
                continue
            ok = _agrees(cell["level"], observed)
            total += 1
            agree += ok
            mark = "  " if ok else "✗ "
            print(f"  {mark}{names[fid]:<20} 判定 {LEVEL_ZH[cell['level']] or '空':<4} 实测 {observed}"
                  + ("" if ok or not cell["problems"] else f"   ({'; '.join(describe(p) for p in cell['problems'])})"))
    if total:
        print(f"\naccuracy: {agree}/{total} = {agree / total:.0%}   (M0 gate: >= 90%)")
    else:
        print("\nno tested results yet: fill calibration/%s.yaml" % soc)
    return 0
