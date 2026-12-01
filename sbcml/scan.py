"""Scan one kernel release tag into ``cache/<tag>.json.gz``.

Stored gzipped (~10x smaller).  A released tag never changes, so each tag is scanned once and the result
committed.  The cache keeps, per board .dts, every node that has a
``compatible`` (path, compatible list, status) plus the label table, and a
driver index trimmed to the compatibles those boards actually use.
"""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

from . import kernel as K
from .drivers import index_drivers
from .dts import board_dts_files, compile_dts

SCHEMA = 2  # 2: per-board "model"


def scan_tag(repo: Path, tag: str, vendor: str, socs: list[str], cache_dir: Path, force: bool = False) -> Path:
    out = cache_dir / f"{tag}.json.gz"
    existing = json.loads(gzip.decompress(out.read_bytes())) if out.exists() and not force else None
    if existing and existing.get("schema") != SCHEMA:
        existing = None  # never merge boards scanned under an older format
    wanted_key = f"{vendor}:{','.join(sorted(socs))}"
    retry_only: set[str] | None = None
    if existing and existing.get("schema") == SCHEMA and wanted_key in existing.get("scopes", []):
        if not existing.get("errors") or existing.get("sparse") == K.sparse_key():
            # nothing failed, or it failed with the checkout we still use:
            # retrying would fail the same way, every run
            print(f"[{tag}] cached", file=sys.stderr)
            return out
        # Cached, but some boards failed to compile (e.g. a header the sparse
        # checkout lacked at the time): retry just those.
        retry_only = set(existing["errors"])
        print(f"[{tag}] cached, retrying {len(retry_only)} failed boards", file=sys.stderr)

    print(f"[{tag}] fetching tree", file=sys.stderr)
    K.checkout(repo, tag)

    boards: dict[str, dict] = dict(existing["boards"]) if existing else {}
    errors: dict[str, str] = dict(existing.get("errors", {})) if existing else {}
    for dts in board_dts_files(repo, vendor, socs):
        rel = str(dts.relative_to(repo / "arch/arm64/boot/dts"))
        if retry_only is not None and rel not in retry_only:
            continue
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
            "root_compatible": tree["root_compatible"],
            "labels": tree["labels"],
            "nodes": {p: n for p, n in tree["nodes"].items() if n["compatible"]},
        }
    print(f"[{tag}] {len(boards)} boards, indexing drivers", file=sys.stderr)

    used = {c for b in boards.values() for n in b["nodes"].values() for c in n["compatible"]}
    full = index_drivers(repo)
    drivers = {c: full[c] for c in sorted(used) if c in full}

    scopes = sorted(set((existing or {}).get("scopes", [])) | {wanted_key})
    data = {"schema": SCHEMA, "tag": tag, "scopes": scopes, "drivers": drivers, "boards": boards, "errors": errors,
            "sparse": K.sparse_key()}
    cache_dir.mkdir(parents=True, exist_ok=True)
    # mtime=0: identical scans give byte-identical files, so git sees no change
    out.write_bytes(gzip.compress(json.dumps(data, sort_keys=True, separators=(",", ":")).encode(), mtime=0))
    print(f"[{tag}] wrote {out} ({out.stat().st_size // 1024} KiB)", file=sys.stderr)
    return out
