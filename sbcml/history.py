"""When each board's tree first appeared in a release, before the scan starts.

The feature scan starts at v6.1; a board that was in mainline years before
would read "in mainline since v6.1". Which .dts files a release has is a
listing of one directory, cheap to ask GitHub for, and a released tag never
changes: each older tag is listed once and kept in cache/dts-history.json.
A tag that cannot be listed today is tried again next run; meanwhile those
boards read "v6.1 or earlier", which is true.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from .kernel import tag_key
from .log import warn
from .net import urlopen

API = "https://api.github.com/repos/torvalds/linux/contents/arch/arm64/boot/dts/{vendor}?ref={tag}"


def _list(vendor: str, tag: str) -> list[str] | None:
    headers = {"User-Agent": "sbc-mainline/0.1", "Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):  # Actions: 1000 requests an hour, not 60
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    req = urllib.request.Request(API.format(vendor=vendor, tag=tag), headers=headers)
    try:
        items = json.loads(urlopen(req, timeout=30).read())
    except urllib.error.HTTPError as ex:
        if ex.code == 404:
            return []  # the directory did not exist yet
        raise
    return sorted(i["name"] for i in items if i.get("name", "").endswith(".dts"))


def load(cache_file: Path) -> tuple[dict[str, list[str]], bool]:
    """({tag: [dts names]}, complete): complete when every release before the
    scan's start was listed."""
    try:
        d = json.loads(cache_file.read_text())
        return d.get("tags", {}), bool(d.get("complete"))
    except (OSError, ValueError):
        return {}, False


def update(cache_file: Path, tags: list[str], vendor: str = "rockchip") -> dict[str, list[str]]:
    """{tag: [dts file names]} for every tag given, fetching only the ones
    not kept yet."""
    have, _ = load(cache_file)
    for tag in tags:
        if tag in have:
            continue
        try:
            have[tag] = _list(vendor, tag)
        except Exception as ex:  # noqa: BLE001 - next run tries again
            warn(f"dts history: {tag} not listed ({type(ex).__name__}); boards read 'or earlier' until it is")
            break  # most likely rate-limited: stop, keep what we have
    out = {"complete": all(t in have for t in tags), "tags": {t: have[t] for t in sorted(have, key=tag_key)}}
    cache_file.write_text(json.dumps(out, indent=0) + "\n")
    return have


def first_seen(history: dict[str, list[str]]) -> dict[str, str]:
    """dts file name -> the first listed tag that has it."""
    first: dict[str, str] = {}
    for tag in sorted(history, key=tag_key):
        for name in history[tag]:
            first.setdefault(name, tag)
    return first


COMMIT_API = "https://api.github.com/repos/torvalds/linux/commits/{tag}"


def release_dates(cache_file: Path, tags: list[str]) -> dict[str, str]:
    """{tag: ISO date of its commit}, each looked up once (a tag never moves)."""
    try:
        have = json.loads(cache_file.read_text())
    except (OSError, ValueError):
        have = {}
    for tag in tags:
        if tag in have:
            continue
        headers = {"User-Agent": "sbc-mainline/0.1", "Accept": "application/vnd.github+json"}
        if os.environ.get("GITHUB_TOKEN"):
            headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
        try:
            c = json.loads(urlopen(urllib.request.Request(COMMIT_API.format(tag=tag), headers=headers), timeout=30).read())
            have[tag] = c["commit"]["committer"]["date"]
        except Exception as ex:  # noqa: BLE001 - next run tries again
            warn(f"release date for {tag} not found ({type(ex).__name__})")
            break
    cache_file.write_text(json.dumps({t: have[t] for t in sorted(have, key=tag_key)}, indent=0) + "\n")
    return have
