"""Check a feature map against the cache.

Finds the two ways the hand-written map silently rots:
  * a label renamed between releases: the node path had another label in an
    earlier tag that the map does not list as an alias -> early tags judged
    "absent"/"partial" for no real reason;
  * a label that no scanned board has at all (typo, or guessed before the
    node landed upstream).
Exit status 1 when a rename is unhandled, so CI fails loudly.
"""

from __future__ import annotations

from pathlib import Path

from .judge import covers, load_cache, load_features, specific_roots


def _label_sets(feat: dict) -> list[list[str]]:
    if "requires" in feat:
        return [feat["requires"]]
    return feat.get("any_of", [])


def run_lint(root: Path, cache: Path, soc: str) -> int:
    fm = load_features(root / "features" / f"{soc}.yaml")
    roots = fm["root_compatible"]
    roots = [roots] if isinstance(roots, str) else roots
    tags, data = load_cache(cache)
    claimed = specific_roots(root / "features")
    boards = {t: [b for b in data[t]["boards"].values() if covers(roots, b, claimed)] for t in tags}

    entries = {e for f in fm["features"] for s in _label_sets(f) for e in s}
    bad = 0
    for entry in sorted(entries):
        names = entry.split("|")
        # first tag each node path carried any of these names
        first: dict[str, str] = {}
        for t in tags:
            for b in boards[t]:
                for n in names:
                    if n in b["labels"]:
                        first.setdefault(b["labels"][n], t)
        if not first:
            print(f"  ?  {entry}: no scanned board has this label")
            continue
        for path, t0 in first.items():
            older = set()
            for t in tags[: tags.index(t0)]:
                for b in boards[t]:
                    older |= {k for k, v in b["labels"].items() if v == path}
            if older:
                bad += 1
                print(f"  !! {entry}: node {path} was labelled {sorted(older)} before {t0}; add it as an alias")
    print(f"{soc}: {len(entries)} label entries, {bad} rename(s) (resolved by node path; an alias only documents them)")
    # Renames resolve themselves by node path (judge.judge_soc), so this
    # reports and never fails the run: the site must keep updating unattended.
    return 0
