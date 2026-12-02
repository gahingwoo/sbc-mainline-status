"""Which Mesa release first supports a GPU or NPU, from Mesa's own source.

For each Mesa x.y.0 release: the Mali models panfrost's table lists
(src/panfrost/model/pan_model.c, before 25.3 src/panfrost/lib/pan_props.c),
and whether the rocket (Rockchip NPU), lima (Mali-400/450) and etnaviv
drivers and the Teflon frontend are there. Each release is read once and kept
in cache/mesa.json (a tag does not change); only new releases are fetched.
"""

from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

from .log import warn
from .net import urlopen

API = "https://gitlab.freedesktop.org/api/v4/projects/mesa%2Fmesa/repository/tags?per_page=100&page={page}&search=%5Emesa-"
RAW = "https://gitlab.freedesktop.org/mesa/mesa/-/raw/{tag}/{path}"
UA = {"User-Agent": "sbc-mainline/1.0"}
FIRST = (22, 0)  # panfrost's table has its present form from here
TABLES = ["src/panfrost/model/pan_model.c", "src/panfrost/lib/pan_props.c"]
DIRS = {"rocket": "src/gallium/drivers/rocket/meson.build", "lima": "src/gallium/drivers/lima/meson.build",
        "etnaviv": "src/gallium/drivers/etnaviv/meson.build", "teflon": "src/gallium/frontends/teflon/meson.build",
        "freedreno": "src/gallium/drivers/freedreno/meson.build", "v3d": "src/gallium/drivers/v3d/meson.build",
        "vc4": "src/gallium/drivers/vc4/meson.build"}
_MODEL = re.compile(r'MODEL\([^"\n]*"([TG]\d+)[^"]*"')


def _get(url: str) -> str | None:
    try:
        with urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except Exception as ex:  # noqa: BLE001
        if getattr(ex, "code", None) == 404:
            return None
        raise


def releases() -> list[str]:
    tags: set[str] = set()
    for page in range(1, 6):
        got = json.loads(_get(API.format(page=page)) or "[]")
        tags |= {t["name"] for t in got if re.fullmatch(r"mesa-\d+\.\d+\.0", t["name"])}
        if len(got) < 100:
            break
    key = lambda t: tuple(int(x) for x in t[5:].split("."))
    return sorted((t for t in tags if key(t)[:2] >= FIRST), key=key)


def read_release(tag: str) -> dict:
    out: dict = {"panfrost": []}
    for path in TABLES:
        text = _get(RAW.format(tag=tag, path=path))
        if text and _MODEL.search(text):
            out["panfrost"] = sorted({"Mali-" + m for m in _MODEL.findall(text)})
            break
    for name, path in DIRS.items():
        out[name] = _get(RAW.format(tag=tag, path=path)) is not None
    return out


def update(cache: Path) -> dict:
    """cache/mesa.json, with any Mesa release not read yet."""
    path = cache / "mesa.json"
    try:
        have = json.loads(path.read_text())
    except (OSError, ValueError):
        have = {}
    try:
        for tag in releases():
            # a release read before a driver was added to DIRS is read again
            if tag not in have or any(k not in have[tag] for k in DIRS):
                have[tag] = read_release(tag)
        path.write_text(json.dumps(have, indent=1, sort_keys=True) + "\n")
    except Exception as ex:  # noqa: BLE001 - the releases read so far stand
        warn(f"Mesa releases not read ({type(ex).__name__}: {ex}); keeping what was read before")
    return have


def first_support(mesa: dict) -> dict:
    """{"Mali-G610": "mesa-24.1.0", "rocket": "mesa-25.3.0", ...}: the first
    release read that has each; the first release read means that or earlier."""
    key = lambda t: tuple(int(x) for x in t[5:].split("."))
    out: dict[str, str] = {}
    for tag in sorted(mesa, key=key):
        r = mesa[tag]
        for m in r.get("panfrost", []):
            out.setdefault(m, tag)
        for k in DIRS:
            if r.get(k):
                out.setdefault(k, tag)
    return out
