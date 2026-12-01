"""What changed between two boards.json files, appended to data/changelog.json.

Each kernel release and each Armbian kernel bump becomes one dated entry:
boards added or removed upstream, features whose level changed at the
latest release, and Armbian branch kernel versions that moved.  The page
and a later RSS feed read this file; nothing here is rendered yet.
"""

from __future__ import annotations

import json
from pathlib import Path

MAX_ENTRIES = 500


def diff(old: dict, new: dict) -> dict:
    ob = {b["id"]: b for b in old.get("boards", [])}
    nb = {b["id"]: b for b in new.get("boards", [])}
    entry: dict = {"latest_tag": new["sources"]["latest_tag"]}
    if old.get("sources", {}).get("latest_tag") != new["sources"]["latest_tag"]:
        entry["new_release"] = new["sources"]["latest_tag"]
    entry["boards_added"] = sorted(set(nb) - set(ob))
    entry["boards_removed"] = sorted(set(ob) - set(nb))

    feats = []
    for bid in sorted(set(ob) & set(nb)):
        for fid, f in nb[bid]["features"].items():
            before = ob[bid]["features"].get(fid, {}).get("level")
            if before != f["level"]:
                feats.append({"board": bid, "feature": fid, "from": before, "to": f["level"]})
    entry["features"] = feats

    kernels = []
    for bid in sorted(set(ob) & set(nb)):
        before = {(a["id"], br): v.get("kernel") for a in ob[bid]["armbian"] for br, v in a["branches"].items()}
        for a in nb[bid]["armbian"]:
            for br, v in a["branches"].items():
                if before.get((a["id"], br)) != v.get("kernel") and (a["id"], br) in before:
                    kernels.append({"board": a["id"], "branch": br, "from": before[(a["id"], br)], "to": v.get("kernel")})
    entry["armbian_kernels"] = kernels
    return entry


def is_empty(entry: dict) -> bool:
    return not any(entry.get(k) for k in ("new_release", "boards_added", "boards_removed", "features", "armbian_kernels"))


def append(path: Path, entry: dict, date: str) -> None:
    log = json.loads(path.read_text()) if path.exists() else []
    log.insert(0, {"date": date, **entry})
    path.write_text(json.dumps(log[:MAX_ENTRIES], ensure_ascii=False, indent=1) + "\n")
