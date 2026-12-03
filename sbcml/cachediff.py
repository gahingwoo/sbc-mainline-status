"""What a full rescan changed in cache/, by content.

The workflow runs this after a full rescan, before committing. A file counts
as changed only if its content differs from the committed one once the code
fingerprint ("code") is set aside: a change to the code that made a file
rewrites its fingerprint but is not a rescan that disagrees with the cache.

    python -m sbcml cachediff [--exclude PATH ...]
"""

from __future__ import annotations

import gzip
import json
import subprocess
from pathlib import Path

# fields that say which code or run made a file, not what it holds
FINGERPRINTS = ("code",)
# fields that name the revision of a live source a file was made from: when
# one moved, the file follows that source, and a change is news
SOURCES = ("openwrt", "armbian")


def is_news(old, new) -> bool:
    """A change that is not a rescan disagreeing: the file's source moved on
    (its OpenWrt or Armbian revision), or it only gained entries (a cache of
    answers that grows: patch arrival, release history)."""
    if isinstance(old, dict) and isinstance(new, dict):
        if any(k in old and k in new and old[k] != new[k] for k in SOURCES):
            return True
        return set(old) <= set(new) and all(old[k] == new[k] for k in old)
    return False


def _load(raw: bytes, name: str):
    if name.endswith(".gz"):
        raw = gzip.decompress(raw)
    if name.endswith((".json", ".json.gz")):
        data = json.loads(raw)
        if isinstance(data, dict):
            for k in FINGERPRINTS:
                data.pop(k, None)
        return data
    return raw


def changed(root: Path, exclude: list[str]) -> list[str]:
    """Files under cache/ that existed in HEAD and were rewritten with other
    content (added or removed files are news: a new release or package)."""
    git = lambda *a, **k: subprocess.run(["git", "-C", str(root), *a], capture_output=True, check=True, **k).stdout
    names = git("diff", "--name-only", "--diff-filter=M", "--", "cache", *[f":!{e}" for e in exclude], text=True).split()
    out = []
    for name in names:
        try:
            old = _load(git("show", f"HEAD:{name}"), name)
            new = _load((root / name).read_bytes(), name)
        except (ValueError, OSError):
            out.append(name)  # unreadable either side: report it
            continue
        if old != new and not is_news(old, new):
            out.append(name)
    return out


def run(root: Path, exclude: list[str]) -> int:
    diff = changed(root, exclude)
    if diff:
        print(f"::warning::Full rescan differs from the cache in {len(diff)} files: {' '.join(diff)}. "
              "The fresh result replaces it.")
        for name in diff:
            print(f"differs: {name}")
    else:
        print("Full rescan matches the cache (code fingerprints aside).")
    return 0
