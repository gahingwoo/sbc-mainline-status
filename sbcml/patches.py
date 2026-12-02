"""Armbian's device tree patches, followed towards mainline.

For each Armbian family this site pairs, the patches its current and edge
branches apply (patch/kernel/archive/<dir>, the directory armbian/build itself
works out: armbian.patch_dir) that touch arm64 device trees. Each is followed:

  in mainline            its device tree change applies in reverse to the
                          files of the newest release (the change is there),
                          or a file it adds is there in another form
  in linux-next           the same against the newest next tag
  on the list             patchwork.kernel.org (its REST API) knows a patch of
                          that subject in the vendor's project: its state,
                          series version, date and lore link
  Armbian only            none of these

Facts only: what each source says, with a link; no word on whether a patch
will land. Vendor (BSP) branches are not followed: their patches are not meant
for mainline. Kept in cache/armbian-patches.json; patchwork answers are kept
a week (cache/patchwork.json), so a run asks only about what changed.
"""

from __future__ import annotations

import datetime as dt
import email
import hashlib
import json
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

from .log import warn
from .net import urlopen

PATCHWORK = "https://patchwork.kernel.org/api/1.3/patches/?project={project}&q={q}&order=-date&per_page=20"
# a vendor directory's patchwork project (Allwinner, Broadcom and CIX post to
# linux-arm-kernel)
PROJECTS = {"rockchip": 131, "amlogic": 337, "mediatek": 221, "qcom": 92, "freescale": 421, "nvidia": 444,
            "ti": 10, "allwinner": 62, "broadcom": 62, "cix": 62}
UA = {"User-Agent": "sbc-mainline/1.0"}
DTS = "arch/arm64/boot/dts/"
BRANCHES = ("current", "edge")


def norm_subject(s: str) -> str:
    """'[PATCH v3 2/5] arm64: dts: rockchip: Add X' -> 'arm64: dts: rockchip: add x'."""
    s = re.sub(r"^(\s*\[[^\]]*\]\s*)+", "", s or "")
    return re.sub(r"\s+", " ", s).strip().lower()


def read_patch(path: Path) -> dict | None:
    """Subject, the device tree files it touches, and its device tree part."""
    text = path.read_text(errors="replace")
    msg = email.message_from_string(text.split("\n---\n", 1)[0] if "\n---\n" in text else text)
    subject = " ".join((msg.get("Subject") or "").split())
    if re.search(r"(?m)^diff --git ", text):
        parts = re.split(r"(?m)^(?=diff --git )", text)
        dt_parts = [x for x in parts[1:] if x.startswith(f"diff --git a/{DTS}")]
        files = sorted(set(re.findall(r"^diff --git a/(\S+) b/", "".join(dt_parts), re.M)))
        new = sorted(set(re.findall(r"^diff --git a/(\S+) b/\S+\nnew file mode", "".join(dt_parts), re.M)))
    else:
        # quilt (OpenWrt): each file starts at its --- line, the path on +++
        parts = re.split(r"(?m)^(?=--- (?:a/|/dev/null))", text)
        dt_parts = [x for x in parts[1:] if re.search(rf"(?m)^\+\+\+ b/{re.escape(DTS)}", x)]
        files = sorted(set(re.findall(r"(?m)^\+\+\+ b/(\S+)", "".join(dt_parts))))
        new = sorted(set(re.findall(r"(?m)^--- /dev/null\s*\n\+\+\+ b/(\S+)", "".join(dt_parts))))
    if not dt_parts:
        return None
    return {"file": path.name, "subject": subject, "key": norm_subject(subject), "files": files,
            "new": new, "diff": "".join(dt_parts)}


def _show(repo: Path, ref: str, path: str) -> bytes | None:
    r = subprocess.run(["git", "-C", str(repo), "show", f"{ref}:{path}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def in_tree(repo: Path, ref: str, p: dict) -> str | None:
    """Is the patch's device tree change in this release? "same" when it
    applies in reverse to the files as they are at ref (its change is
    there), "file" when a file it adds is there in another form, None
    otherwise. Needs no history: the repository is shallow by design."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        present = []
        for f in p["files"]:
            blob = _show(repo, ref, f)
            if blob is not None:
                (root / f).parent.mkdir(parents=True, exist_ok=True)
                (root / f).write_bytes(blob)
                present.append(f)
        if not present:
            return None
        subprocess.run(["git", "init", "-q", str(root)], capture_output=True)
        r = subprocess.run(["git", "-C", str(root), "apply", "-R", "--check", "-"], input=p["diff"].encode(), capture_output=True)
        if r.returncode == 0:
            return "same"
        if p["new"] and all(f in present for f in p["new"]):
            return "file"
    return None


def on_patchwork(project: int, p: dict, cache: dict) -> dict | None:
    """Patchwork's newest patch of this subject in the project: state,
    version, date, lore link. Answers are kept a week."""
    key = f"{project}:{p['key']}"
    got = cache.get(key)
    today = dt.date.today()
    # kept a week; an answer from before the series' newest version was asked
    # for is asked again
    if got and dt.date.fromisoformat(got["asked"]) > today - dt.timedelta(days=7) \
            and (not got.get("hit") or "latest" in got["hit"]):
        return got.get("hit")
    words = re.sub(r"^[\w\s-]*?:\s*", "", p["key"])[:120]  # the part after "arm64: dts: rockchip:"
    url = PATCHWORK.format(project=project, q=urllib.parse.quote(words))
    with urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        items = json.load(r)
    hit = None
    for it in items:
        if norm_subject(it.get("name", "")) == p["key"]:
            series = (it.get("series") or [{}])[0]
            msgid = (it.get("msgid") or "").strip("<>")
            hit = {"state": it.get("state"), "date": (it.get("date") or "")[:10], "version": series.get("version"),
                   "series": series.get("name"), "url": f"https://lore.kernel.org/r/{msgid}" if msgid else it.get("web_url")}
            # the series may have moved on with this patch reworded or dropped
            # (rocket v18 has no "request the core clocks by name"): its newest
            # version under the same name, as patchwork lists it
            hit["latest"] = latest_series(project, series.get("name")) if series.get("name") else None
            break
    cache[key] = {"asked": today.isoformat(), "hit": hit}
    return hit


SERIES = "https://patchwork.kernel.org/api/1.3/series/?project={project}&q={q}&order=-date&per_page=30"


def latest_series(project: int, name: str) -> dict | None:
    """The newest version of a series of this name in the project."""
    url = SERIES.format(project=project, q=urllib.parse.quote(name[:120]))
    with urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        items = [s for s in json.load(r) if (s.get("name") or "").strip() == name.strip()]
    if not items:
        return None
    s = max(items, key=lambda s: (s.get("version") or 0, s.get("date") or ""))
    return {"version": s.get("version"), "date": (s.get("date") or "")[:10], "url": s.get("web_url")}


def update(root: Path, cache: Path, armbian: Path, families: dict[str, set], tags: list[str]) -> dict:
    """cache/armbian-patches.json: each mainline-based Armbian patch
    directory of the families paired here, its device tree patches and where
    each stands. Fails loudly when a directory armbian/build names is not
    there or nothing parses, rather than publishing nothing."""
    from .armbian import family_branch, patch_dir
    from .build import vendor_kernel
    dirs: dict[str, dict] = {}
    for vendor, fams in families.items():
        for fam in sorted(fams):
            for br in BRANCHES:
                fb = family_branch(armbian, fam, br)
                if not fb or vendor_kernel(br, fb):
                    continue  # no such branch, or a vendor (BSP) kernel
                d = patch_dir(armbian, fam, br)
                if d:
                    rec = dirs.setdefault(d, {"vendor": vendor, "branches": set(), "kernel": fb.get("KERNEL_MAJOR_MINOR")})
                    rec["branches"].add(br)
    # the patch directories only: armbian/build is a sparse checkout
    subprocess.run(["git", "-C", str(armbian), "sparse-checkout", "add", *[f"patch/kernel/{d}" for d in dirs]],
                   capture_output=True, timeout=1800)
    # a branch with no patches has no directory (TI's k3 edge); all of them
    # missing means armbian/build moved its patches
    missing = [d for d in dirs if not (armbian / "patch/kernel" / d).is_dir()]
    if dirs and len(missing) == len(dirs):
        raise RuntimeError(f"no Armbian patch directory found: {', '.join(missing)}")
    for d in missing:
        dirs.pop(d)
    out, total, nxt = follow(root, cache, armbian / "patch/kernel", dirs, tags)
    if not total:
        raise RuntimeError("no Armbian device tree patch parsed: armbian/build may have moved its patches")
    data = {"armbian": subprocess.run(["git", "-C", str(armbian), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip(),
            "release": tags[-1], "next": nxt, "dirs": out}
    (cache / "armbian-patches.json").write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    return data


def follow(root: Path, cache: Path, base: Path, dirs: dict[str, dict], tags: list[str]) -> tuple[dict, int, str | None]:
    """Each device tree patch of each directory (relative to base) and where
    it stands. dirs: {dir: {"vendor", "branches", "kernel"}}. Shared by
    Armbian's patches and OpenWrt's; patchwork's answers kept in
    cache/patchwork.json."""
    repo = root / "work/linux"
    nxt = sorted(subprocess.run(["git", "-C", str(repo), "tag", "-l", "next-*"], capture_output=True, text=True).stdout.split())
    nxt = nxt[-1] if nxt else None
    pw_path = cache / "patchwork.json"
    try:
        pw = json.loads(pw_path.read_text())
    except (OSError, ValueError):
        pw = {}
    out, total = {}, 0
    for d, info in sorted(dirs.items()):
        items = []
        for f in sorted((base / d).rglob("*.patch")):
            p = read_patch(f)
            if not p:
                continue
            if (how := in_tree(repo, tags[-1], p)):
                st = {"where": "release", "tag": tags[-1], "how": how}
            elif nxt and (how := in_tree(repo, nxt, p)):
                st = {"where": "next", "tag": nxt, "how": how}
            else:
                try:
                    hit = on_patchwork(PROJECTS.get(info["vendor"], 62), p, pw)
                except Exception as ex:  # noqa: BLE001 - patchwork down: say nothing about the list this run
                    warn(f"patchwork not asked ({type(ex).__name__}: {ex})")
                    hit = None
                st = {"where": "list", **hit} if hit else {"where": "none"}
            items.append({"file": str(f.relative_to(base / d)), "subject": p["subject"],
                          "files": [x.removeprefix(DTS) for x in p["files"]], "status": st})
        total += len(items)
        out[d] = {"vendor": info["vendor"], "branches": sorted(info["branches"]), "kernel": info["kernel"], "patches": items}
    pw_path.write_text(json.dumps(pw, indent=1, sort_keys=True) + "\n")
    return out, total, nxt
