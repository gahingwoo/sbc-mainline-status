"""The day each page's content last changed, for <lastmod> in sitemap.xml.

Search engines use lastmod only while it proves right, and the site is rendered
twice a day whether anything moved or not. So the day is kept per page in
data/page-dates.json, with a hash of the words in the page's <main>: another
layout, the links at the foot of the page or the time of the build are no change.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

FILE = "page-dates.json"  # in data/: {"zh/board/x": ["2026-12-22", "<hash>"], ...}

_MAIN = re.compile(r"<main\b.*?</main>", re.S)
_NOT_WORDS = re.compile(r"<(script|style|svg|footer)\b.*?</\1>|<[^>]*>", re.S)
# when it was built, which commit of a source was read, and the version of socc that
# looked at the board: what it found is on the page as well
_BUILD = re.compile(r"\d{4}-\d\d-\d\dT[\d:.]+(?:Z|[+-][\d:]+)?|\b(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b"
                    r"|(?<=\bsocc)\s+\d+\.\d+\.\d+"
                    r"|(?<=, updated )[^\n]*|(?<=，)[^\n，]*(?= 更新)")


def content_hash(page: str) -> str:
    main = _MAIN.search(page)
    words = _BUILD.sub("", _NOT_WORDS.sub("\n", main.group() if main else page))
    return hashlib.sha256(" ".join(words.split()).encode()).hexdigest()[:12]


def update(dates: dict[str, list[str]], site: Path, day: str) -> dict[str, list[str]]:
    """*dates* with *day* for the pages under *site* that are new or changed.

    A page that is missing keeps its row: the check page is left out while PyPI is down."""
    new = dict(dates)
    for page in sorted(site.glob("**/index.html")):
        rel = page.parent.relative_to(site).as_posix()
        found = content_hash(page.read_text())
        old = dates.get(rel)
        new[rel] = old if old and old[1] == found else [day, found]
    return new


def load(data: Path) -> dict[str, list[str]]:
    try:
        return json.loads((data / FILE).read_text())
    except (OSError, ValueError):
        return {}


def save(data: Path, dates: dict[str, list[str]]) -> None:
    # a line per page, so a commit shows which pages changed
    rows = ",\n".join(f"{json.dumps(rel)}: {json.dumps(row)}" for rel, row in sorted(dates.items()))
    (data / FILE).write_text("{\n" + rows + "\n}\n")
