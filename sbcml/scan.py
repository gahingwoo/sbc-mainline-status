"""Scan one kernel release tag into ``cache/<tag>.json.gz``.

Stored gzipped (~10x smaller).  A released tag never changes, so each tag is
scanned once and the result committed, along with the fingerprint of the code
that scanned it (fingerprint.scan_code): when that code changes, every tag is
scanned again.  The cache keeps, per board .dts, every node that has a
``compatible`` (path, compatible list, status) plus the label table, and a
driver index trimmed to the compatibles those boards actually use.
"""

from __future__ import annotations

import gzip
import json
import re
import sys
from pathlib import Path

from . import kernel as K
from .drivers import bus_name_match, child_walk_match, index_drivers
from .dts import board_dts_files, compile_dts
from .fingerprint import scan_code

SCHEMA = 2  # 2: per-board "model"


# (cache file) tags a forced scan has already started over in this run: the
# first vendor scanned starts the file anew, the others add to it
_STARTED_OVER: set[Path] = set()


def scan_tag(repo: Path, tag: str, vendor: str, socs: list[str], cache_dir: Path, force: bool = False) -> Path:
    out = cache_dir / f"{tag}.json.gz"
    # force: ignore what an earlier run cached, not what this run's earlier
    # vendors wrote (each vendor is its own call into the same file)
    fresh = force and out.resolve() not in _STARTED_OVER
    if fresh:
        _STARTED_OVER.add(out.resolve())
    existing = json.loads(gzip.decompress(out.read_bytes())) if out.exists() and not fresh else None
    code = scan_code()
    if existing and existing.get("code") != code:
        # made by other code: never reuse or merge any of it
        print(f"[{tag}] cached by other code ({existing.get('code')} != {code}), scanning again", file=sys.stderr)
        existing = None
    wanted_key = f"{vendor}:{','.join(sorted(socs))}"
    if existing and wanted_key in existing.get("scopes", []):
        # Failed boards stay failed: the same code and checkout would fail
        # the same way. A change to either changes the fingerprint.
        print(f"[{tag}] cached", file=sys.stderr)
        return out

    print(f"[{tag}] fetching tree", file=sys.stderr)
    K.checkout(repo, tag)

    boards: dict[str, dict] = dict(existing["boards"]) if existing else {}
    errors: dict[str, str] = dict(existing.get("errors", {})) if existing else {}
    for dts in board_dts_files(repo, vendor, socs):
        rel = str(dts.relative_to(repo / "arch/arm64/boot/dts"))
        try:
            tree = compile_dts(repo, dts)
        except Exception as e:  # keep going; a broken board must not hide the others
            msg = getattr(e, "stderr", "") or str(e)
            errors[rel] = msg.strip()[-2000:]
            print(f"[{tag}] FAILED {rel}", file=sys.stderr)
            continue
        errors.pop(rel, None)
        boards[rel] = {
            "model": tree["model"],
            "chassis": tree.get("chassis"),
            "root_compatible": tree["root_compatible"],
            "labels": tree["labels"],
            "nodes": {p: n for p, n in tree["nodes"].items() if n["compatible"]},
            "wired": True,  # nodes carry "phys" and "speed" (dts.wiring)
        }
    print(f"[{tag}] {len(boards)} boards, indexing drivers", file=sys.stderr)

    used = {c for b in boards.values() for n in b["nodes"].values() for c in n["compatible"]}
    full = index_drivers(repo)
    drivers = {c: full[c] for c in sorted(used) if c in full}
    # a node on an I2C or SPI bus with no of_device_id entry binds a driver
    # whose id table has its name (drivers.bus_name_match)
    for b in boards.values():
        for path, n in b["nodes"].items():
            bus = re.match(r"(i2c|spi)(@|$)", path.rsplit("/", 2)[-2] if path.count("/") > 1 else "")
            for c in n["compatible"]:
                if c not in drivers and bus and (hit := bus_name_match(c, full, bus.group(1))):
                    drivers[c] = hit
            # nor one a driver takes by finding its parent by name and walking
            # the children (dpaa2-mac.c and "dpmacs")
            if (hit := child_walk_match(path, full)):
                for c in n["compatible"]:
                    drivers.setdefault(c, hit)

    scopes = sorted(set((existing or {}).get("scopes", [])) | {wanted_key})
    data = {"schema": SCHEMA, "code": code, "tag": tag, "scopes": scopes, "drivers": drivers, "boards": boards,
            "errors": errors}
    cache_dir.mkdir(parents=True, exist_ok=True)
    # mtime=0: identical scans give byte-identical files, so git sees no change
    out.write_bytes(gzip.compress(json.dumps(data, sort_keys=True, separators=(",", ":")).encode(), mtime=0))
    print(f"[{tag}] wrote {out} ({out.stat().st_size // 1024} KiB)", file=sys.stderr)
    return out
