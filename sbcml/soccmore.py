"""What else socc knows of a board: memory and interrupt conflicts, and pads.

The parts are the check page's own (web/check/more.py), run here on every
mainline board, so that page and site name a finding alike:

- cache/socc/more.json.gz: each board's conflicts and, for Rockchip, its pads.
  The board pages show them; the check page says of the reader's conflicts on
  how many of mainline's boards they are too.
- work/check/boards-*.zip: each chip maker's board .dts files, for the check
  page's comparison with mainline. Not in the repository: like the packs of
  webcheck.py they are made again or fetched from the site by their hash.

It follows what socc.py put online and may not hold up the site: a board that
fails is left out, and if nothing works, or the results are of another socc or
release than the one online, the pages go without these parts.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import socc, webcheck
from .fingerprint import source_tree
from .log import warn

DTS = "arch/arm64/boot/dts/"
EXAMPLES = ("example.dts", "example-conflict.dts")  # the second is added to the first
MAX_GAINED = 0.1  # share of the boards that may have a conflict new to the board pages
MAX_FAILED = 0.1  # share of the boards it may fail on
TIMEOUT = 60  # seconds for a board; the slowest takes about two

# Reads boards, a line each, as the check page's worker does: with the page's
# own Python files, its include files and socc in pure Python.
_CHILD = r"""
import importlib.util, json, sys
here, work, packs = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
def load(name, file):
    spec = importlib.util.spec_from_file_location(name, f"{here}/{file}")
    sys.modules[name] = module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
check, more = load("site_check", "check.py"), load("site_more", "more.py")
vendor = None
for line in sys.stdin:
    job = json.loads(line)
    try:
        if job["vendor"] != vendor:
            vendor = job["vendor"]
            check.kernel.clear()
            includes, boards = (open(f"{work}/check/{name}", "rb").read() for name in packs[vendor])
            check.add_pack(includes)
            more.add_boards(vendor, boards)
        raw = job["text"].encode() if job.get("text") else more._boards[vendor][0][job["dts"]]
        out = {}
        if job.get("text"):
            got = json.loads(check.check(job["dts"], raw, [], vendor))
            out["errors"] = got["result"]["summary"]["error"] if "result" in got else None
        else:
            more.start(job["dts"].rsplit("/", 1)[-1], raw, [], vendor)
            soc = more._model["model"].name
            found, pads = json.loads(more.part("conflicts")), json.loads(more.part("pads"))
            out = {"soc": soc, "conflicts": found and found["findings"], "pads": pads}
    except Exception as e:
        out = {"failed": f"{type(e).__name__}: {e}"[:300]}
    print(json.dumps(out), flush=True)
"""


def _batch(jobs: list[dict], site: Path, here: Path, work: Path, packs: dict) -> list[dict]:
    """The answers to jobs. After a crash or a hang, the jobs behind the one
    that did it go to a new process."""
    out: list[dict] = []
    while len(out) < len(jobs):
        rest = jobs[len(out):]
        with tempfile.TemporaryDirectory() as home:
            env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(site), "HOME": home, "PYTHONDONTWRITEBYTECODE": "1"}
            try:
                p = subprocess.run([sys.executable, "-c", _CHILD, str(here), str(work), json.dumps(packs)], cwd=home, env=env, text=True, timeout=TIMEOUT + 3 * len(rest),
                                   input="".join(json.dumps(j) + "\n" for j in rest), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                said = p.stdout
            except subprocess.TimeoutExpired as ex:
                said = ex.stdout or ""
                said = said.decode(errors="replace") if isinstance(said, bytes) else said
        out += [json.loads(x) for x in said.split("\n")[:-1]]
        if len(out) < len(jobs):
            out.append({"failed": "socc crashed or took too long"})
    return out


def _vendor(dts: str) -> str:
    return dts.removeprefix(DTS).split("/")[0]


def run(work: Path, packs: dict, boards: list[str], whl: Path, workers: int = 4) -> tuple[dict, bool]:
    """board -> its answer, and whether the check page's examples still show
    what they are for. packs: maker -> its two zips in work/check."""
    here = webcheck.WEB
    clean, conflict = ((here / f).read_text() for f in EXAMPLES)
    jobs = [{"dts": b, "vendor": _vendor(b)} for b in sorted(boards) if _vendor(b) in packs]
    size = 24
    batches = [jobs[i:i + size] for i in range(0, len(jobs), size)]
    batches.append([{"dts": "example.dts", "vendor": "rockchip", "text": t} for t in (clean, clean + conflict)])
    with tempfile.TemporaryDirectory() as td, ThreadPoolExecutor(workers) as pool:
        with zipfile.ZipFile(whl) as z:
            z.extractall(td)
        answers = list(pool.map(lambda b: _batch(b, Path(td), here, work, packs), batches))
    a, b = answers.pop()
    found = {j["dts"]: r for batch, got in zip(batches, answers) for j, r in zip(batch, got)}
    return found, a.get("errors") == 0 and bool(b.get("errors"))


def code() -> str:
    """What the cached results depend on, beside socc and the kernel."""
    here = webcheck.WEB
    return "".join(source_tree(p.read_text()) for p in (Path(__file__), here / "check.py", here / "more.py")) + "".join(
        (here / f).read_text() for f in EXAMPLES)


def pack_name(vendor: str, sha256: str) -> str:
    return f"boards-{vendor}-{sha256[:10]}.zip"


def make_packs(work: Path, kernel: Path, boards) -> dict[str, str]:
    """A zip in work/check for each chip maker's board files; maker -> its hash."""
    by_vendor: dict[str, dict[str, bytes]] = {}
    for b in boards:
        by_vendor.setdefault(_vendor(b), {})[b] = (kernel / b).read_bytes()
    out = {}
    for v, files in sorted(by_vendor.items()):
        raw = webcheck.pack(files)
        out[v] = hashlib.sha256(raw).hexdigest()
        socc._write(work / "check" / pack_name(v, out[v]), raw)
    return out


def judge(last: dict | None, new: dict) -> list[str]:
    """Conflicts the board pages are not to show: a new socc can be wrong about
    many boards at once, and nobody looks at it first. known: those shown."""
    before = set(last["known"]) if last else None
    on = {b: {f["key"] for f in source_errors(new, b)} for b in new["boards"]}
    keys = set().union(*on.values())
    checked = sum(r["conflicts"] is not None for r in new["boards"].values())
    if before is None or sum(bool(k - before) for k in on.values()) <= MAX_GAINED * checked:
        return []
    return sorted(keys - before)


def update(root: Path, work: Path, checkout, online: dict, force: bool = False) -> bool:
    """Make cache/socc/more.json.gz again for the socc and the release that are
    online (socc.load) where they or the code here changed. checkout: gives a
    kernel tree at a tag, asked for only when needed."""
    last = load(root)
    whl, tag, boards = socc.wheel(work, online["wheel"]), online["tag"], sorted(online["boards"])
    key = hashlib.sha256(json.dumps([tag, online["wheel"]["sha256"], online["packs"], boards, code()]).encode()).hexdigest()[:16]
    if not force and last and last["key"] == key:
        have(work, last, checkout)
        return False
    packs = make_packs(work, checkout(tag), boards)
    found, examples = run(work, {v: (webcheck._pack_name(v, h), pack_name(v, packs[v])) for v, h in online["packs"].items() if v in packs}, boards, whl)
    failed = {b: r["failed"] for b, r in sorted(found.items()) if "failed" in r}
    if len(failed) > MAX_FAILED * len(found):
        raise RuntimeError(f"it failed on {len(failed)} boards, {next(iter(failed))}: {next(iter(failed.values()))}")
    if failed:
        warn("no conflicts and pads for " + "; ".join(f"{Path(b).stem} ({why})" for b, why in list(failed.items())[:20]))
    if not examples:
        warn("the check page's examples do not show what they should any more, they are left out")
    data = {"key": key, "tag": tag, "socc": online["socc"], "examples": examples, "packs": packs, "held": [],
            "boards": {b: r for b, r in found.items() if "failed" not in r}}
    data["held"] = judge(last, data)
    if data["held"]:
        warn(f"{len(data['held'])} new conflicts are on too many boards at once, the board pages leave them out: {data['held'][0]}")
    data["known"] = sorted({f["key"] for b in data["boards"] for f in source_errors(data, b)})
    socc._write(root / "cache/socc/more.json.gz", gzip.compress(json.dumps(data, sort_keys=True, separators=(",", ":")).encode(), mtime=0))
    return True


def have(work: Path, data: dict, checkout=None) -> dict[str, str]:
    """The packs that are in work, fetched from the site or made if they were
    not. Another zlib makes other bytes of the same files: then the page goes
    without the comparison until the next release."""
    got = {}
    for v, sha256 in data["packs"].items():
        name = pack_name(v, sha256)
        try:
            socc.fetch(work / "check" / name, sha256, [socc.published(name)])
        except OSError:
            if not checkout:
                continue
            made, checkout = make_packs(work, checkout(data["tag"]), data["boards"]), None
            if made.get(v) != sha256:
                continue
        got[v] = name
    return got


def load(root: Path) -> dict | None:
    """The results; None if there are none that can be read."""
    try:
        d = json.loads(gzip.decompress((root / "cache/socc/more.json.gz").read_bytes()))
        for r in d["boards"].values():
            (r["soc"], r["conflicts"], r["pads"])
        (d["key"], d["examples"], d["packs"].items(), d["held"], d["known"])
        return d if isinstance(d["tag"], str) and isinstance(d["socc"], str) else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, EOFError) as ex:
        warn(f"cache/socc/more.json.gz cannot be read, pages go without it: {type(ex).__name__}: {ex}")
        return None


# ---- for the board pages ---------------------------------------------------------

_CHIP = re.compile(r"/(?:i2c|spi|mdio)[^/]*@[^/]*/")  # a chip outside the SoC


def source_errors(data: dict | None, dts: str) -> list[dict]:
    """A board's conflicts that are a mistake in the kernel source whatever the
    board is like. Left out: warnings; several chips on one interrupt pin,
    which boards do wire together, only with a risk; and what overlaps RAM,
    which the boot loader has a say in. The check page shows those too."""
    r = (data or {}).get("boards", {}).get(dts) or {}
    out = []
    for f in r.get("conflicts") or []:
        paths = [n[0] for n in f["nodes"]]
        ram = any(p.startswith(("/reserved-memory/", "/memory@")) for p in paths)
        if f["severity"] == "error" and f["key"] not in data["held"] and not ram and not (f["kind"] == "interrupt" and all(_CHIP.search(p) for p in paths)):
            out.append(f)
    return out


def counts(data: dict | None) -> dict[str, dict[str, int]]:
    """conflict -> soc -> on how many of its boards it is."""
    out: dict[str, dict[str, int]] = {}
    for r in (data or {}).get("boards", {}).values():
        for key in {f["key"] for f in r["conflicts"] or []}:
            n = out.setdefault(key, {})
            n[r["soc"]] = n.get(r["soc"], 0) + 1
    return {k: dict(sorted(n.items())) for k, n in sorted(out.items())}


# ---- for the check page ------------------------------------------------------------

def publish(work: Path, data: dict | None, results: dict, boards: list[dict], dst: Path) -> dict:
    """Copy what the page needs into dst, its assets; return what goes into its
    index. known: for each board, the findings mainline's own tree of it has."""
    known: dict[str, set[str]] = {}
    vendors: dict[str, dict[str, list[dict]]] = {}
    for b in boards:
        if not b["compatible"]:
            continue
        first, dts = b["compatible"][0], b["dts"]
        keys = {f'{f["code"]} {f["location"]}' for f in (results["boards"].get(dts) or {}).get("findings", ())}
        r = ((data or {}).get("boards", {}).get(dts) or {})
        keys |= {f["key"] for f in r.get("conflicts") or ()}
        known.setdefault(first, set()).update(keys)
        if r:
            vendors.setdefault(_vendor(dts), {}).setdefault(first, []).append({
                "id": b["id"], "model": b["model"] or b["id"], "dts": dts,
                "peripherals": [{k: p[k] for k in ("path", "compatible", "enabled")} for p in b.get("peripherals", ())]})
    out: dict = {"known": {c: sorted(k) for c, k in sorted(known.items()) if k}}
    if not data:
        return out
    packs = {}
    for v, name in have(work, data).items():
        if v not in vendors:
            continue
        shutil.copy(work / "check" / name, dst)
        raw = json.dumps(vendors[v], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        info = f"boards-{v}-{hashlib.sha256(raw).hexdigest()[:10]}.json"
        (dst / info).write_bytes(raw)
        packs[v] = {"file": name, "info": info, "boards": sorted(vendors[v])}
    out["more"] = {"conflicts": counts(data), "packs": packs}
    return out
