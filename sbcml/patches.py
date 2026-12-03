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
PATCHES_OF = "https://patchwork.kernel.org/api/1.3/patches/?project={project}&series={series}&per_page=100"
PATCHWORK_HASH = "https://patchwork.kernel.org/api/1.3/patches/?project={project}&hash={hash}&order=-date"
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
    """Subject, the device tree files it touches, and its device tree part
    (the first patch of the file)."""
    return parse_patch(path.read_text(errors="replace"), path.name)


def read_patches(path: Path, kind: str = "dts") -> list[dict]:
    """Each patch in the file that touches a device tree (kind "dts") or
    anything else, drivers mostly (kind "driver"). A file can hold a whole
    series (`git format-patch --stdout`: Armbian's rk3576-npu-v14.patch is
    14 patches): each is followed on its own, under its own subject."""
    text = path.read_text(errors="replace")
    parts = re.split(r"(?m)^(?=From [0-9a-f]{40} )", text)
    parts = [x for x in parts if x.strip()] if len(parts) > 2 else [text]
    out = []
    for i, x in enumerate(parts, 1):
        p = parse_patch(x, path.name if len(parts) == 1 else f"{path.name} ({i}/{len(parts)})", kind)
        if p:
            out.append(p)
    return out


def all_files(text: str) -> set[str]:
    """Every file a patch (git or quilt format) changes."""
    return set(re.findall(r"(?m)^\+\+\+ b/(\S+)", text))


# what is not a driver change: device trees, their binding headers, docs
NOT_DRIVER = (DTS, "include/dt-bindings/", "Documentation/")


def parse_patch(text: str, name: str = "", kind: str = "dts") -> dict | None:
    msg = email.message_from_string(text.split("\n---\n", 1)[0] if "\n---\n" in text else text)
    subject = " ".join((msg.get("Subject") or "").split())
    want = (lambda f: f.startswith(DTS)) if kind == "dts" else (lambda f: not f.startswith(NOT_DRIVER))
    if re.search(r"(?m)^diff --git ", text):
        parts = re.split(r"(?m)^(?=diff --git )", text)
        dt_parts = [x for x in parts[1:] if (m := re.match(r"diff --git a/(\S+)", x)) and want(m.group(1))]
        files = sorted(set(re.findall(r"^diff --git a/(\S+) b/", "".join(dt_parts), re.M)))
        new = sorted(set(re.findall(r"^diff --git a/(\S+) b/\S+\nnew file mode", "".join(dt_parts), re.M)))
    else:
        # quilt (OpenWrt): each file starts at its --- line, the path on +++
        parts = re.split(r"(?m)^(?=--- (?:a/|/dev/null))", text)
        dt_parts = [x for x in parts[1:] if (m := re.search(r"(?m)^(?:\+\+\+|---) (?:[ab]/)(\S+)", x)) and want(m.group(1))]
        files = sorted(set(re.findall(r"(?m)^\+\+\+ b/(\S+)", "".join(dt_parts))))
        new = sorted(set(re.findall(r"(?m)^--- /dev/null\s*\n\+\+\+ b/(\S+)", "".join(dt_parts))))
    if not dt_parts:
        return None
    return {"file": name, "subject": subject, "key": norm_subject(subject), "files": files,
            "new": new, "diff": "".join(dt_parts), "hash": pw_hash(text), "all_files": sorted(all_files(text))}


def pw_hash(text: str) -> str | None:
    """Patchwork's hash of a patch's diff (patchwork.parser.hash_diff): file
    names without their first directory, hunk headers without line numbers,
    only +, - and context lines. The same change under another subject has
    the same hash."""
    m = re.search(r"(?m)^(diff --git |--- (?:a/|/dev/null))", text)
    if not m:
        return None
    diff = re.split(r"(?m)^-- $", text[m.start():], maxsplit=1)[0]  # up to git's signature
    hunk = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")
    name = re.compile(r"^(---|\+\+\+) (\S+)")
    h = hashlib.sha1()
    for line in (diff.replace("\r", "").strip() + "\n").split("\n"):
        if not line:
            continue
        if (fm := name.match(line)):
            line = fm.group(1) + " " + ("a/" if fm.group(1) == "---" else "b/") + "/".join(fm.group(2).split("/")[1:])
        elif (hm := hunk.match(line)):
            line = "@@ -%d +%d @@" % tuple(int(x) if x else 1 for x in hm.groups())
        elif line[0] not in "-+ ":
            continue
        h.update((line + "\n").encode())
    return h.hexdigest()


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


def arrived(repo: Path, tags: list[str], p: dict, known: dict) -> tuple[str, bool]:
    """The release a change merged in mainline arrived in: the oldest of the
    unbroken run of releases, back from the newest, it applies in reverse
    to (no history needed: each release's files are read on their own).
    (tag, True) when it is in the oldest release followed, so arrived then
    or before. Releases do not change, so the answer is kept by content."""
    from . import kernel as K
    key = hashlib.sha256(p["diff"].encode()).hexdigest()[:16]
    if key in known and known[key][0] in tags:
        return tuple(known[key])
    first = tags[-1]
    for t in reversed(tags[:-1]):
        try:
            K.fetch_tag(repo, t)
        except Exception:  # noqa: BLE001 - a release that cannot be fetched today: stop there
            break
        if in_tree(repo, t, p) != "same":
            break
        first = t
    known[key] = [first, first == tags[0]]
    return first, first == tags[0]


# ------------------------------------------------- which list, which project --

def maintainers(repo: Path, tag: str) -> list[dict]:
    """MAINTAINERS at a release, section by section: its file patterns (F),
    the ones it excludes (X), its lists (L) and patchwork (Q)."""
    text = (_show(repo, tag, "MAINTAINERS") or b"").decode("utf-8", "replace")
    out = []
    for block in re.split(r"\n\s*\n", text):
        sec: dict[str, list] = {"F": [], "X": [], "L": [], "Q": []}
        for line in block.splitlines():
            m = re.match(r"^([FXLQ]):\s*(\S+)", line)
            if m:
                sec[m.group(1)].append(m.group(2))
        if sec["F"] and (sec["L"] or sec["Q"]):
            out.append(sec)
    return out


def _covers(pattern: str, path: str) -> bool:
    """MAINTAINERS' F: rules: a trailing / is a directory and all below it,
    shell wildcards match within the path, else the file or directory."""
    import fnmatch
    if pattern.endswith("/"):
        return path.startswith(pattern)
    if any(c in pattern for c in "*?["):
        return fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(path, pattern + "/*")
    return path == pattern or path.startswith(pattern + "/")


PW_PROJECTS = "https://patchwork.kernel.org/api/1.3/projects/?per_page=250"
# lists whose patchwork project goes by another list's address
PW_LIST_ALIAS = {"netdev@vger.kernel.org": "netdevbpf"}


def pw_projects(cache: Path) -> dict[str, int]:
    """patchwork.kernel.org's projects by list address and by name, read
    once a month (cache/patchwork-projects.json)."""
    path = cache / "patchwork-projects.json"
    try:
        have = json.loads(path.read_text())
        if dt.date.fromisoformat(have["asked"]) > dt.date.today() - dt.timedelta(days=30):
            return have["projects"]
    except (OSError, ValueError, KeyError):
        have = None
    try:
        items, url = [], PW_PROJECTS
        while url:
            with urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                items += json.load(r)
                m = re.search(r'<([^>]+)>; rel="next"', r.headers.get("Link") or "")
                url = m.group(1) if m else None
    except Exception:  # noqa: BLE001 - patchwork down: the last list, or none
        return have["projects"] if have else {}
    projects = {p["list_email"].lower(): p["id"] for p in items if p.get("list_email")}
    projects |= {"link:" + p["link_name"]: p["id"] for p in items}
    path.write_text(json.dumps({"asked": dt.date.today().isoformat(), "projects": projects}, indent=1, sort_keys=True) + "\n")
    return projects


def projects_for(files: list[str], sections: list[dict], projects: dict[str, int], fallback: int | None) -> list[int]:
    """The patchwork projects a change to these files is posted to, most
    specific first: the MAINTAINERS sections covering them (the longest
    pattern first), each its patchwork (Q) and its lists' projects (L); the
    vendor's own project last. At most three."""
    hits = []
    for sec in sections:
        # the catch-all section (F: *, LKML) says nothing about where
        best = max((len(p) for p in sec["F"] if p != "*" for f in files if _covers(p, f)
                    and not any(_covers(x, f) for x in sec["X"])), default=0)
        if best:
            hits.append((best, sec))
    out: list[int] = []
    for _, sec in sorted(hits, key=lambda h: -h[0]):
        for q in sec["Q"]:
            m = re.match(r"https?://patchwork\.kernel\.org/project/([^/]+)", q)
            if m and (pid := projects.get("link:" + m.group(1))) and pid not in out:
                out.append(pid)
        for addr in sec["L"]:
            addr = addr.lower()
            if addr == "linux-kernel@vger.kernel.org":
                continue  # LKML, which one patchwork project wrongly claims as its list
            pid = projects.get("link:" + PW_LIST_ALIAS[addr]) if addr in PW_LIST_ALIAS else projects.get(addr)
            if pid and pid not in out:
                out.append(pid)
    if fallback and fallback not in out:
        out.append(fallback)
    return out[:3]


def _get(url: str):
    with urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.load(r)


def _fresh(cache: dict, project: int, p: dict) -> bool:
    """Whether on_patchwork would answer from its cache, asking nothing."""
    got = cache.get(f"{project}:{p['key']}")
    return bool(got) and dt.date.fromisoformat(got["asked"]) > dt.date.today() - dt.timedelta(days=7) \
        and got.get("hash") == p.get("hash") and (not got.get("hit") or "versions" in got["hit"])


def on_patchwork(project: int, p: dict, cache: dict) -> dict | None:
    """Patchwork's newest patch in the project with this patch's content
    (patchwork's own hash of the diff, so a reworded subject still matches),
    else with this subject: state, version, date, lore link, and how it
    matched ("content" or "subject"). Answers are kept a week."""
    key = f"{project}:{p['key']}"
    got = cache.get(key)
    today = dt.date.today()
    # kept a week; an answer from before the series' newest version or the
    # content match was asked for is asked again
    if got and dt.date.fromisoformat(got["asked"]) > today - dt.timedelta(days=7) \
            and got.get("hash") == p.get("hash") and (not got.get("hit") or "versions" in got["hit"]):
        return got.get("hit")
    words = re.sub(r"^[\w\s-]*?:\s*", "", p["key"])[:120]  # the part after "arm64: dts: rockchip:"
    items = _get(PATCHWORK.format(project=project, q=urllib.parse.quote(words)))
    same = [it for it in items if norm_subject(it.get("name", "")) == p["key"]]
    exact = [it for it in same if p.get("hash") and it.get("hash") == p["hash"]]
    if not exact and p.get("hash"):
        exact = _get(PATCHWORK_HASH.format(project=project, hash=p["hash"]))
    hit = None
    # the same content can be in several versions of a series (unchanged
    # from v14 to v15): all of them are named, and the first one linked
    ver = lambda x: (x.get("series") or [{}])[0].get("version") or 1
    versions = sorted({ver(x) for x in exact}) if exact else None
    if exact:
        exact = sorted(exact, key=ver)
    if (it := next(iter(exact or same), None)):
        series = (it.get("series") or [{}])[0]
        msgid = (it.get("msgid") or "").strip("<>")
        hit = {"state": it.get("state"), "date": (it.get("date") or "")[:10], "version": series.get("version"),
               "series": series.get("name"), "url": f"https://lore.kernel.org/r/{msgid}" if msgid else it.get("web_url"),
               "match": "content" if exact else "subject", "subject": _strip(it.get("name")),
               "versions": versions or [series.get("version") or 1]}
        hit["dts"] = _dts(_get(it["url"]).get("diff") or "") if it.get("url") else None
        # the series may have moved on with this patch reworded, merged into
        # another or dropped (rocket v18 took "request the core clocks by
        # name" into "take the core clocks and resets from the devicetree"):
        # this patch's counterpart in its newest version
        hit["latest"] = latest_series(project, series.get("name")) if series.get("name") else None
        lt = hit["latest"]
        if lt and (lt.get("version") or 1) > max(hit["versions"]) and lt.get("id"):
            hit["now"] = counterpart(project, lt, p)
        else:
            # the newest version holding this content is where it stands now
            new = exact[-1] if exact else it
            nm = (new.get("msgid") or "").strip("<>")
            hit["now"] = {"state": new.get("state"), "date": (new.get("date") or "")[:10], "version": ver(new),
                          "url": f"https://lore.kernel.org/r/{nm}" if nm else new.get("web_url"),
                          "dts": hit["dts"], "match": "same", "name": _strip(new.get("name"))}
    cache[key] = {"asked": today.isoformat(), "hash": p.get("hash"), "hit": hit}
    return hit


SERIES = "https://patchwork.kernel.org/api/1.3/series/?project={project}&q={q}&order=-date&per_page=30"


def latest_series(project: int, name: str) -> dict | None:
    """The newest version of a series of this name in the project."""
    url = SERIES.format(project=project, q=urllib.parse.quote(name[:120]))
    items = [s for s in _get(url) if (s.get("name") or "").strip() == name.strip()]
    if not items:
        return None
    s = max(items, key=lambda s: (s.get("version") or 0, s.get("date") or ""))
    return {"version": s.get("version"), "date": (s.get("date") or "")[:10], "url": s.get("web_url"), "id": s.get("id")}


def _dts(diff: str) -> dict | None:
    """The device tree part of a diff, as in_tree takes it."""
    p = parse_patch(diff) if diff else None
    return {k: p[k] for k in ("files", "new", "diff")} if p else None


def _strip(name: str) -> str:
    return re.sub(r"^(\s*\[[^\]]*\]\s*)+", "", name or "").strip()


def counterpart(project: int, latest: dict, p: dict) -> dict | None:
    """This patch in the series' newest version: the one with the same
    content (patchwork's hash), else the same subject, else the one alone in
    touching most of the same files (a patch reworded and reworked). None
    when none of them is there."""
    items = _get(PATCHES_OF.format(project=project, series=latest["id"]))
    pick, how = next((it for it in items if p.get("hash") and it.get("hash") == p["hash"]), None), "content"
    if not pick:
        pick, how = next((it for it in items if norm_subject(it.get("name", "")) == p["key"]), None), "subject"
    detail = None
    if not pick:
        mine, scored = set(p.get("all_files") or []), []
        for it in items[:40]:
            d = _get(it["url"])
            theirs = all_files(d.get("diff") or "")
            if mine and theirs:
                scored.append((len(mine & theirs) / len(mine | theirs), it, d))
        scored.sort(key=lambda x: -x[0])
        if scored and scored[0][0] > 0 and (len(scored) == 1 or scored[1][0] < scored[0][0]):
            _, pick, detail = scored[0]
            how = "files"
    if not pick:
        return None
    detail = detail or _get(pick["url"])
    msgid = (pick.get("msgid") or "").strip("<>")
    return {"version": latest.get("version"), "date": (pick.get("date") or "")[:10], "state": pick.get("state"),
            "name": _strip(pick.get("name")), "url": f"https://lore.kernel.org/r/{msgid}" if msgid else pick.get("web_url"),
            "match": how, "dts": _dts(detail.get("diff") or "")}


DRIVER_BUDGET = 300  # new patchwork queries a run spends on driver patches (each can take several requests)


def update_drivers(root: Path, cache: Path, armbian: Path, families: dict[str, set], tags: list[str]) -> dict:
    """cache/armbian-driver-patches.json: the same directories' patches to
    everything but device trees (drivers mostly), followed as the device
    tree ones are, each on the lists MAINTAINERS names for its files. New
    patchwork queries are shared out over runs (DRIVER_BUDGET a run); a
    patch not asked yet says so."""
    dirs = armbian_dirs(armbian, families)
    out, total, nxt = follow(root, cache, armbian / "patch/kernel", dirs, tags, kind="driver", budget=DRIVER_BUDGET)
    if not total:
        raise RuntimeError("no Armbian driver patch parsed: armbian/build may have moved its patches")
    data = {"armbian": subprocess.run(["git", "-C", str(armbian), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip(),
            "release": tags[-1], "next": nxt,
            "dirs": {d: {**v, "families": sorted(dirs[d]["families"])} for d, v in out.items()}}
    (cache / "armbian-driver-patches.json").write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    return data


def armbian_dirs(armbian: Path, families: dict[str, set]) -> dict[str, dict]:
    """Each mainline-based Armbian patch directory of the families paired
    here: {dir: {"vendor", "branches", "kernel", "families"}}."""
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
                    rec = dirs.setdefault(d, {"vendor": vendor, "branches": set(), "kernel": fb.get("KERNEL_MAJOR_MINOR"),
                                              "families": set()})
                    rec["branches"].add(br)
                    rec["families"].add(fam)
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
    return dirs


def update(root: Path, cache: Path, armbian: Path, families: dict[str, set], tags: list[str]) -> dict:
    """cache/armbian-patches.json: each mainline-based Armbian patch
    directory of the families paired here, its device tree patches and where
    each stands. Fails loudly when a directory armbian/build names is not
    there or nothing parses, rather than publishing nothing."""
    dirs = armbian_dirs(armbian, families)
    out, total, nxt = follow(root, cache, armbian / "patch/kernel", dirs, tags)
    if not total:
        raise RuntimeError("no Armbian device tree patch parsed: armbian/build may have moved its patches")
    data = {"armbian": subprocess.run(["git", "-C", str(armbian), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip(),
            "release": tags[-1], "next": nxt, "dirs": out}
    (cache / "armbian-patches.json").write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    return data


def follow(root: Path, cache: Path, base: Path, dirs: dict[str, dict], tags: list[str],
           kind: str = "dts", budget: int | None = None) -> tuple[dict, int, str | None]:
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
    if kind != "dts":
        sections = maintainers(repo, tags[-1])
        pw_ids = pw_projects(cache)
    arr_path = cache / "patch-arrival.json"
    try:
        arr = json.loads(arr_path.read_text())
    except (OSError, ValueError):
        arr = {}
    out, total = {}, 0
    for d, info in sorted(dirs.items()):
        items = []
        for f, p in ((f, p) for f in sorted((base / d).rglob("*.patch")) for p in read_patches(f, kind)):
            if (how := in_tree(repo, tags[-1], p)):
                st = {"where": "release", "tag": tags[-1], "how": how}
                if how == "same":
                    st["since"], st["since_or_earlier"] = arrived(repo, tags, p, arr)
            elif nxt and (how := in_tree(repo, nxt, p)):
                st = {"where": "next", "tag": nxt, "how": how}
            else:
                vendor_pw = PROJECTS.get(info["vendor"], 62)
                # a device tree patch goes to the vendor's list; a driver
                # patch to its subsystem's, as MAINTAINERS says
                cands = [vendor_pw] if kind == "dts" else projects_for(p["files"], sections, pw_ids, vendor_pw)
                hit, unasked = None, False
                for proj in cands:
                    if budget is not None and not _fresh(pw, proj, p):
                        if budget <= 0:
                            unasked = True  # over this run's share of queries: asked on a later run
                            break
                        budget -= 1
                    try:
                        hit = on_patchwork(proj, p, pw)
                    except Exception as ex:  # noqa: BLE001 - patchwork down: say nothing about the list this run
                        warn(f"patchwork not asked ({type(ex).__name__}: {ex})")
                        hit = None
                    if hit:
                        break
                st = {"where": "list", **hit} if hit else {"where": "unasked" if unasked else "none"}
                # the list's own version of it (newest first) may be in
                # mainline or linux-next where Armbian's copy no longer applies
                for c in ((hit.get("now") or {}), hit) if hit else ():
                    if not c.get("dts"):
                        continue
                    if (how := in_tree(repo, tags[-1], c["dts"])):
                        st = {"where": "release", "tag": tags[-1], "how": "list", "version": c["version"], "url": c["url"]}
                        if how == "same":
                            st["since"], st["since_or_earlier"] = arrived(repo, tags, c["dts"], arr)
                    elif nxt and (how := in_tree(repo, nxt, c["dts"])):
                        st = {"where": "next", "tag": nxt, "how": "list", "version": c["version"], "url": c["url"]}
                    else:
                        continue
                    break
            # the diffs stay in the patchwork cache, not in the published data
            st = {k: v for k, v in st.items() if k != "dts"}
            if isinstance(st.get("now"), dict):
                st["now"] = {k: v for k, v in st["now"].items() if k != "dts"}
            items.append({"file": str(f.relative_to(base / d)) + p["file"].removeprefix(f.name), "subject": p["subject"],
                          "files": [x.removeprefix(DTS) for x in p["files"]],
                          **({"new": [x.removeprefix(DTS) for x in p["new"]]} if p.get("new") else {}), "status": st})
        total += len(items)
        out[d] = {"vendor": info["vendor"], "branches": sorted(info["branches"]), "kernel": info["kernel"], "patches": items}
    pw_path.write_text(json.dumps(pw, indent=1, sort_keys=True) + "\n")
    arr_path.write_text(json.dumps(arr, indent=1, sort_keys=True) + "\n")
    return out, total, nxt
