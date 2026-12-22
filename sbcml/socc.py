"""socc (https://github.com/gahingwoo/SoC-Consistency) on mainline's own trees.

socc looks for contradictions inside a device tree: a pad two enabled devices
select, a node named for another address than its reg. Its errors in a board's
mainline tree go on the board's page, as problems of the kernel source.

Nobody has to look after this. Each run asks PyPI for the newest socc and the
site for the newest kernel release, and a pair of the two that is not online
yet is tried: socc runs over every board, and the check page's own worker
checks two trees under node (webcheck.trial). It goes online if it is no worse
than what is there (judge); if not, everything stays as it was, each page
naming the socc and the release it shows, and the run says why in a warning.

- cache/socc/results.json.gz: what is online: the pair, its findings, and the
  hashes of the check page's include files (webcheck.py). One file, so that a
  run cut off anywhere leaves the two pages in step.
- cache/socc/version.json: the socc last accepted; "refused", pairs that
  failed and why, so that each is tried once; "seen", what a flood reported.

By hand, only in an emergency: set "hold": true in version.json with the
version, sha256 and url wanted. PyPI is then not asked, and that socc goes
online without being compared.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import zipfile
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request

from .fingerprint import source_tree
from .log import warn
from .net import urlopen

INDEX = "https://pypi.org/simple/soc-consistency/"
_WHEEL = re.compile(r"soc_consistency-([0-9][0-9.]*)-py3-none-any\.whl")
TIMEOUT = 60  # seconds a board may take; the slowest takes about one

# When a new pair is worse than what is online. From v6.15 to v7.4, release by
# release, socc 1.7.1 failed on no board and lost none, and at most 2.6% of the
# boards gained an error (v6.18: two misnamed nodes in rk3588's .dtsi).
MAX_FAILED = 10   # boards socc may crash or hang on; it stops there
MAX_LOST = 0.05   # share of the boards checked before that it may leave out
MAX_GAINED = 0.1  # share of them that may have an error they had not


class Refused(Exception):
    """A pair that was tried and does not go online. Anything else that goes
    wrong (no network, no node) is tried again on the next run."""


# ---- files from elsewhere ------------------------------------------------------

def published(name: str) -> str:
    """Where the site itself has a file of the check page: the last resort
    when its maker's server is down or has dropped it."""
    from .render import SITE_URL
    return f"{SITE_URL}assets/check/{name}"


def fetch(dst: Path, sha256: str, urls: list[str]) -> Path:
    """dst with this content, from the first address that has it."""
    if dst.exists() and hashlib.sha256(dst.read_bytes()).hexdigest() == sha256:
        return dst
    why = []
    for url in urls:
        try:
            with urlopen(url) as r:
                raw = r.read()
        except (OSError, HTTPException) as ex:
            why.append(f"{url}: {ex}")
            continue
        if hashlib.sha256(raw).hexdigest() == sha256:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(raw)
            return dst
        why.append(f"{url}: not the file it should be")
    raise OSError("; ".join(why))


def newest(pythons: list[str]) -> dict:
    """The newest release on PyPI that is final, not yanked, and has a wheel
    for each of these Pythons (the site's and the browser's)."""
    from packaging.specifiers import SpecifierSet
    from packaging.version import Version

    with urlopen(Request(INDEX, headers={"Accept": "application/vnd.pypi.simple.v1+json"})) as r:
        files = json.load(r)["files"]
    found = []
    for f in files:
        m = _WHEEL.fullmatch(f["filename"])  # digits and dots only: no pre-release
        if (m and not f.get("yanked") and f["url"].startswith("https://files.pythonhosted.org/")
                and re.fullmatch("[0-9a-f]{64}", f["hashes"]["sha256"])
                and all(p in SpecifierSet(f.get("requires-python") or "") for p in pythons)):
            found.append((Version(m[1]), {"version": m[1], "sha256": f["hashes"]["sha256"], "url": f["url"]}))
    return max(found, key=lambda x: x[0])[1]


def wheel(work: Path, socc: dict) -> Path:
    name = f"soc_consistency-{socc['version']}-py3-none-any.whl"
    return fetch(work / "socc" / name, socc["sha256"], [socc["url"], published(name)])


# ---- running it ------------------------------------------------------------------

# One process that checks the files named to it, a line each, through the same
# command a user runs. It is started again after a crash or a hang. socc itself
# says which SoCs it was tried on (TESTED_SOCS), and takes a SoC only from the
# maker the root compatible names, so k3-am642-tqma64xxl is no Allwinner A64.
_CHILD = r"""
import contextlib, io, json, re, sys
from socc.api import TESTED_SOCS
from socc.commands.core import check
real = sys.stdout
for line in sys.stdin:
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                check.main([line.rstrip("\n"), "--no-cache", "--no-preprocess", "--format", "json"], standalone_mode=False)
            except SystemExit:
                pass
        if "raised an exception" in err.getvalue():
            raise RuntimeError(err.getvalue().strip().splitlines()[-1])
        found = json.loads(out.getvalue())["violations"]
        soc = re.search(r"\(SoC: (\S+)\)", err.getvalue()).group(1)
        r = {"soc": soc, "covered": soc in TESTED_SOCS, "findings": [
            {k: v[k] for k in ("code", "severity", "message", "location")} for v in found]}
    except Exception as e:
        r = {"failed": f"{type(e).__name__}: {e}"[:200] + " " + err.getvalue().strip()[-200:]}
    print(json.dumps(r), file=real, flush=True)
"""


def _preprocess(kernel: Path, dts: Path, out: Path) -> None:
    subprocess.run(["cc", "-E", "-P", "-nostdinc", "-undef", "-D__DTS__", "-x", "assembler-with-cpp",
                    "-I", str(kernel / "include"), "-I", str(kernel / "scripts/dtc/include-prefixes"), "-I", str(dts.parent),
                    str(dts), "-o", str(out)], check=True, capture_output=True, text=True, timeout=TIMEOUT)


def _worker(todo: queue.Queue, results: dict, kernel: Path, site: Path, work: Path) -> None:
    """Take boards until none is left; nothing a board does stops the others."""
    child, trace = None, work / "stderr"
    # no configuration of whoever runs this, and none of the run's tokens: an
    # empty home and directory, and an environment of its own
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(site), "HOME": str(work), "PYTHONDONTWRITEBYTECODE": "1"}
    while True:
        try:
            board = todo.get_nowait()
        except queue.Empty:
            break
        dts = work / board.rsplit("/", 1)[-1]
        try:
            _preprocess(kernel, kernel / board, dts)
        except (OSError, subprocess.SubprocessError) as ex:
            results[board] = {"source": f"{ex} {(getattr(ex, 'stderr', '') or '')[-200:]}"}  # not socc's doing
            continue
        try:
            if child is None:
                with trace.open("w") as err:
                    child = subprocess.Popen([sys.executable, "-c", _CHILD], cwd=work, env=env, text=True,
                                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err)
            timer = threading.Timer(TIMEOUT, child.kill)
            timer.start()
            try:
                child.stdin.write(f"{dts}\n")
                child.stdin.flush()
                answer = child.stdout.readline()
            finally:
                timer.cancel()
            if not answer:
                raise RuntimeError("socc crashed or took too long")
            results[board] = json.loads(answer)
        except (OSError, ValueError, RuntimeError) as ex:
            if child:
                child.kill()
                child.communicate()
                child = None
            last = trace.read_text(errors="replace").strip().splitlines()[-1:] if trace.exists() else []
            results[board] = {"failed": " ".join([str(ex), *last])[:300]}
        finally:
            dts.unlink(missing_ok=True)
        if sum("failed" in r for r in list(results.values())) > MAX_FAILED:
            break  # refused already: do not wait for a hang on every board
    if child:
        child.communicate()


def run(kernel: Path, boards: list[str], whl: Path, jobs: int = 4) -> dict:
    """board .dts -> {"soc", "covered", "findings"}, or why there is none:
    {"failed"} by socc's fault, {"source"} by the tree's."""
    with tempfile.TemporaryDirectory() as td:
        site = Path(td) / "site"
        with zipfile.ZipFile(whl) as z:
            z.extractall(site)
        todo: queue.Queue = queue.Queue()
        for b in boards:
            todo.put(b)
        results: dict[str, dict] = {}
        threads = []
        for n in range(jobs):
            (Path(td) / f"w{n}").mkdir()
            threads.append(threading.Thread(target=_worker, args=(todo, results, kernel.resolve(), site, Path(td) / f"w{n}")))
            threads[-1].start()
        for t in threads:
            t.join()
        return results


# ---- what goes online --------------------------------------------------------------

def _facts(r: dict) -> set[str]:
    return {f'{r["soc"]} {f["code"]} {f["location"]}' for f in r["findings"] if f["severity"] == "error"}


def judge(last: dict | None, new: dict, seen: dict) -> tuple[str | None, set[str]]:
    """Why the new results are not to replace the last ones, or None; and the
    errors that boards checked in both have only in the new ones.

    seen: errors of an earlier flood -> the socc and the release it came with.
    One that a later socc still reports in a later release is taken as true:
    otherwise a real mistake in a .dtsi of many boards would keep the site at
    an old release for good."""
    checked = {b: r for b, r in new["boards"].items() if "findings" in r}
    if not checked:
        return "it checked no board", set()
    if not last:
        return None, set()
    before = {b: r for b, r in last["boards"].items() if "findings" in r and b in new["boards"]}
    lost = [b for b in before if b not in checked]
    if len(lost) > MAX_LOST * len(before):
        return f"{len(lost)} of {len(before)} boards checked before are not any more", set()
    gained = {b: _facts(checked[b]) - _facts(r) for b, r in before.items() if b in checked}
    fresh = {b: {f for f in g if f not in seen or new["socc"] == seen[f][0] or new["tag"] == seen[f][1]}
             for b, g in gained.items()}
    n = sum(bool(g) for g in fresh.values())
    facts = set().union(*gained.values())
    if n > MAX_GAINED * len(before):
        return f"{n} of {len(before)} boards checked before have errors they had not", facts
    return None, facts


def _try(root: Path, work: Path, checkout, socc: dict, tag: str, boards: list[str], last: dict | None, state: dict, key: str) -> dict:
    """The results of this socc at this release, if they may go online."""
    from . import webcheck

    whl, kernel = wheel(work, socc), checkout(tag)
    found = run(kernel, boards, whl)
    if all("source" in r for r in found.values()):
        raise RuntimeError(f"no board's source could be preprocessed: {next(iter(found.values()), {}).get('source')}")
    failed = {b: r["failed"] for b, r in sorted(found.items()) if "failed" in r}
    names = "; ".join(f"{Path(b).stem} ({' '.join(why.split())})" for b, why in failed.items())
    if len(failed) > MAX_FAILED:
        raise Refused(f"it fails on more than {MAX_FAILED} boards: {names}")
    # why: "failed", or "soc" for one socc was not tried on
    new = {"key": key, "tag": tag, "socc": socc["version"], "wheel": socc, "boards": {
        b: {"soc": r["soc"], "findings": r["findings"]} if r.get("covered") else {"why": "soc" if "soc" in r else "failed"}
        for b, r in found.items()}}
    if not state.get("hold"):
        why, facts = judge(last, new, state["seen"])
        if why:
            for f in facts:
                state["seen"].setdefault(f, [socc["version"], tag])
            raise Refused(why)
    new["packs"] = webcheck.trial(work, whl, kernel, new)
    failed.update({b: r["source"] for b, r in found.items() if "source" in r})
    if failed:
        warn(f"not checked by socc {socc['version']}: {names or ', '.join(sorted(Path(b).stem for b in failed))}")
    return new


def _write(path: Path, raw: bytes) -> None:
    """All of it or nothing: a run can be cut off anywhere."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".new")
    tmp.write_bytes(raw)
    tmp.replace(path)


def update(root: Path, work: Path, checkout, tag: str, boards: list[str]) -> bool:
    """Put the newest socc and release online if they prove themselves.
    checkout: gives a kernel tree at a tag, asked for only when needed.
    Returns whether anything did."""
    from . import webcheck

    path = root / "cache/socc/version.json"
    try:
        state = json.loads(path.read_text())
        state = {**state, "refused": dict(state.get("refused", {})), "seen": dict(state.get("seen", {}))}
        socc = {k: str(state[k]) for k in ("version", "sha256", "url")}
    except (OSError, ValueError, KeyError, TypeError):
        state, socc = {"refused": {}, "seen": {}}, None  # lost: the newest is the one
    tries = [socc] if socc else []
    if not state.get("hold"):
        try:
            new = newest([".".join(map(str, sys.version_info[:3])), webcheck.PYTHON])
            if not socc or new["version"] != socc["version"]:
                tries.append(new)  # older, too: the one in use was yanked
        except Exception as ex:  # noqa: BLE001 - whatever PyPI answers, the site goes on
            warn(f"PyPI was not read, socc stays at {socc and socc['version']}: {type(ex).__name__}: {ex}")
    code = webcheck.code() + source_tree(Path(__file__).read_text())
    last, done, refused = load(root), False, {}
    for s in tries:
        key = hashlib.sha256(json.dumps([s["sha256"], tag, sorted(boards), code]).encode()).hexdigest()[:16]
        if last and last.get("key") == key:
            continue
        what = f"socc {s['version']} at {tag}"
        why = state["refused"].get(key)
        if not why:
            try:
                last = _try(root, work, checkout, s, tag, boards, last, state, key)
                save(root, last)
                state.update(s, seen={})
                done, refused = True, {}
                continue
            except Refused as ex:
                why = str(ex)[:1000]
            except Exception as ex:  # noqa: BLE001 - tried again on the next run
                warn(f"{what} could not be tried: {type(ex).__name__}: {ex}")
                continue
        refused[key] = why
        warn(f"{what} is not used, {why}. Online stays " + (f"socc {last['socc']} at {last['tag']}" if last else "nothing"))
    state["refused"] = refused
    text = json.dumps(state, indent=1, sort_keys=True) + "\n"
    if not path.exists() or path.read_text() != text:
        _write(path, text.encode())
    return done


def save(root: Path, data: dict) -> None:
    _write(root / "cache/socc/results.json.gz",
           gzip.compress(json.dumps(data, sort_keys=True, separators=(",", ":")).encode(), mtime=0))


def load(root: Path) -> dict | None:
    """What is online; None if there is nothing that can be read."""
    try:
        d = json.loads(gzip.decompress((root / "cache/socc/results.json.gz").read_bytes()))
        for r in d["boards"].values():
            for f in r.get("findings", ()):
                (r["soc"], f["code"], f["severity"], f["message"], f["location"])
        return d if isinstance(d["tag"], str) and isinstance(d["socc"], str) else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, EOFError) as ex:
        warn(f"cache/socc cannot be read, pages go without it: {type(ex).__name__}: {ex}")
        return None


def errors(data: dict, dts: str) -> list[dict] | None:
    """A board's errors, each message once; None: not checked."""
    found = data["boards"].get(dts, {}).get("findings")
    if found is None:
        return None
    return list({f["message"]: f for f in found if f["severity"] == "error"}.values())
