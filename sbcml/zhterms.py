"""Chinese words for the English words in board names, so a reader can search
香橙派 5 or 泰山派 and find Orange Pi 5 and Taishan Pi.

The source is CC-CEDICT (CC BY-SA 4.0), a Chinese-English dictionary kept by
MDBG and its contributors. A Chinese word stands for an English word of a
board name when the dictionary gives one of these:

  a sense that is that word and nothing more: 香蕉 "banana", 猫 "cat",
    树莓 "bramble/raspberry"; a word of two letters only from a sense the
    dictionary marks as a loanword, 派 "(loanword) pi (Greek letter ...)",
    since two-letter senses (to, in, by) stand for most of the language;
  a reading that is that word, for words of two characters or more:
    泰山 Tai4 shan1 -> taishan, 鲁班 Lu3 Ban1 -> luban.

Only English words that some board name has are kept, so the table is small
and every entry leads somewhere. The search on the page turns a query's
Chinese into these words and also searches the query as typed.
"""
from __future__ import annotations

import gzip
import json
import re
import urllib.request
from pathlib import Path

from .log import warn

URL = "https://www.mdbg.net/chinese/export/cedict/cedict_1_0_ts_utf-8_mdbg.txt.gz"
LINE = re.compile(r"^(\S+) (\S+) \[([^\]]+)\] /(.*)/$")
CJK = re.compile(r"^[㐀-鿿]+$")
PAREN = re.compile(r"\([^()]*\)")


def name_words(names: list[str]) -> set[str]:
    """English words of board names, lower case; LubanCat gives luban and cat,
    TaishanPi taishan and pi."""
    out = set()
    for n in names:
        n = re.sub(r"([a-z])([A-Z])", r"\1 \2", n or "")
        out.update(w.lower() for w in re.findall(r"[A-Za-z]{2,}", n))
    return out


def senses(defs: str) -> list[tuple[str, bool]]:
    """Each sense of an entry with its notes in brackets taken out, and whether
    it is marked a loanword: "(loanword) pi (Greek letter Π, π)" is ("pi",
    True), "cat (CL:隻|只[zhi1])" ("cat", False)."""
    out = []
    for d in defs.split("/"):
        for part in d.split(";"):
            loan, prev = "(loanword)" in part, None
            while prev != part:
                prev, part = part, PAREN.sub("", part)
            part = " ".join(part.split()).lower()
            if part:
                out.append((part, loan))
    return out


def terms(lines, words: set[str]) -> dict[str, list[str]]:
    out: dict[str, set[str]] = {}
    for line in lines:
        m = LINE.match(line.rstrip("\n"))
        if not m:
            continue
        _, simp, pinyin, defs = m.groups()
        if not CJK.match(simp):
            continue
        hit = {s for s, loan in senses(defs) if s in words and (len(s) > 2 or loan)}
        if len(simp) >= 2:
            read = re.sub(r"[^a-z]", "", re.sub(r"\d", "", pinyin.lower().replace("u:", "u")))
            if read in words:
                hit.add(read)
        if hit:
            out.setdefault(simp, set()).update(hit)
    return {k: sorted(v) for k, v in sorted(out.items())}


def update(cache: Path, names: list[str]) -> dict[str, list[str]]:
    """cache/zh-terms.json from today's dictionary; the last table if the
    dictionary cannot be read."""
    path = cache / "zh-terms.json"
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": "sbc-mainline/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            text = gzip.decompress(r.read()).decode("utf-8")
        t = terms(text.splitlines(), name_words(names))
        if not t:
            raise ValueError("no words matched")
        path.write_text(json.dumps(t, ensure_ascii=False, indent=0, sort_keys=True) + "\n")
        return t
    except Exception as ex:  # noqa: BLE001 - the last table stands meanwhile
        warn(f"CC-CEDICT not read ({type(ex).__name__}: {ex}); keeping the last Chinese word table")
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            return {}
