"""socc (https://github.com/gahingwoo/SoC-Consistency) on mainline's own trees.

socc looks for contradictions inside a device tree: a pad two enabled devices
select, a node named for another address than its reg. Its errors in a board's
mainline tree go on the board's page, as problems of the kernel source.

Nothing here may hold up the site. A board on which socc crashes, hangs or
leaves a rule out is "not checked" and named in a warning; if socc cannot run
at all, the last results stay. Results are kept in cache/socc/ and made again
for a new release, another socc, or other code here.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

from .fingerprint import source_tree
from .log import warn
from .net import urlopen

# The socc the site uses: this version, this file. To move to another, set
# both (the hash is on pypi.org/project/soc-consistency/#files).
# SOCC_WHEEL=<path> uses a local wheel instead, to try one.
VERSION = "1.7.1"
SHA256 = "37b42378b1933f7081371e55f3b30bf89e856ce7fe5270f8faccbd9795eacb09"

TIMEOUT = 60  # seconds a board may take; the slowest takes about one

# One process that checks the files named to it, a line each, through the same
# command a user runs. It is started again after a crash or a hang. socc itself
# says which SoCs it was tried on (TESTED_SOCS), and takes a SoC only from the
# maker the root compatible names, so k3-am642-tqma64xxl is no Allwinner A64.
_CHILD = r"""
import contextlib, io, json, re, sys
from socc.api import TESTED_SOCS
from socc.commands.core import check
from socc import __version__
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
        r = {"version": __version__, "soc": soc, "covered": soc in TESTED_SOCS, "findings": [
            {k: v[k] for k in ("code", "severity", "message", "location")} for v in found]}
    except Exception as e:
        r = {"failed": f"{type(e).__name__}: {e}"[:200] + " " + err.getvalue().strip()[-200:]}
    print(json.dumps(r), file=real, flush=True)
"""


def wheel() -> tuple[str, bytes]:
    """Name and content of the pinned wheel."""
    local = os.environ.get("SOCC_WHEEL")
    if local:
        return Path(local).name, Path(local).read_bytes()
    name = f"soc_consistency-{VERSION}-py3-none-any.whl"
    with urlopen(f"https://files.pythonhosted.org/packages/py3/s/soc-consistency/{name}") as r:
        raw = r.read()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError(f"{name} is not the file sbcml/socc.py names (sha256 differs)")
    return name, raw


def _preprocess(kernel: Path, dts: Path, out: Path) -> None:
    subprocess.run(["cc", "-E", "-P", "-nostdinc", "-undef", "-D__DTS__", "-x", "assembler-with-cpp",
                    "-I", str(kernel / "include"), "-I", str(kernel / "scripts/dtc/include-prefixes"), "-I", str(dts.parent),
                    str(dts), "-o", str(out)], check=True, capture_output=True, text=True, timeout=TIMEOUT)


def _worker(todo: queue.Queue, results: dict, kernel: Path, site: Path, work: Path) -> None:
    """Take boards until none is left; nothing a board does stops the others."""
    child = None
    # no configuration of whoever runs this: an empty home and directory
    env = {**os.environ, "PYTHONPATH": str(site), "HOME": str(work), "PYTHONDONTWRITEBYTECODE": "1"}
    while True:
        try:
            board = todo.get_nowait()
        except queue.Empty:
            break
        dts = work / board.rsplit("/", 1)[-1]
        try:
            _preprocess(kernel, kernel / board, dts)
            if child is None:
                child = subprocess.Popen([sys.executable, "-c", _CHILD], cwd=work, env=env, text=True,
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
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
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as ex:
            results[board] = {"failed": str(ex)[:300]}
            if child:
                child.kill()
                child.communicate()
                child = None
        finally:
            dts.unlink(missing_ok=True)
    if child:
        child.communicate()


def run(kernel: Path, boards: list[str], raw: bytes, jobs: int = 4) -> dict:
    """board .dts -> {"soc", "covered", "findings"} or {"failed": why}."""
    with tempfile.TemporaryDirectory() as td:
        site, zipped = Path(td) / "site", Path(td) / "socc.whl"
        zipped.write_bytes(raw)
        with zipfile.ZipFile(zipped) as z:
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


def update(root: Path, checkout, tag: str, boards: list[dict], force: bool = False) -> bool:
    """Make cache/socc/results.json.gz again where the release, socc or this
    file changed. checkout: gives a kernel tree at tag, asked for only then."""
    name, raw = wheel()
    key = hashlib.sha256((tag + hashlib.sha256(raw).hexdigest() + source_tree(Path(__file__).read_text())).encode()).hexdigest()[:16]
    out = root / "cache/socc/results.json.gz"
    if not force and out.exists() and json.loads(gzip.decompress(out.read_bytes())).get("key") == key:
        return False
    found = run(checkout(), [b["dts"] for b in boards], raw)
    failed = sorted(b for b, r in found.items() if "failed" in r)
    if len(failed) == len(found):
        raise RuntimeError(f"socc ran on no board ({found[failed[0]]['failed'] if failed else 'none given'})")
    if failed:
        warn("socc did not finish, these boards are not checked: "
             + "; ".join(f"{Path(b).stem} ({' '.join(found[b]['failed'].split())})" for b in failed[:50]) + (" ..." if len(failed) > 50 else ""))
    kept = {}
    for b in boards:
        r = found[b["dts"]]
        # why: "failed", or "soc" for one socc has no data of
        kept[b["dts"]] = ({"why": "failed"} if "failed" in r else {"why": "soc"} if not r["covered"]
                          else {"soc": r["soc"], "findings": r["findings"]})
    versions = {r["version"] for r in found.values() if "version" in r}
    data = {"key": key, "tag": tag, "socc": versions.pop(), "boards": kept}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".new")
    tmp.write_bytes(gzip.compress(json.dumps(data, sort_keys=True, separators=(",", ":")).encode(), mtime=0))
    shutil.move(tmp, out)
    return True


def load(root: Path) -> dict | None:
    """The results render shows; None if there are none it can read."""
    try:
        d = json.loads(gzip.decompress((root / "cache/socc/results.json.gz").read_bytes()))
        return d if all(isinstance(d[k], t) for k, t in (("tag", str), ("socc", str), ("boards", dict))) else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, EOFError) as ex:
        warn(f"cache/socc cannot be read, pages go without it: {ex}")
        return None


def errors(data: dict, dts: str) -> list[dict] | None:
    """A board's errors, each message once; None: not checked."""
    found = data["boards"].get(dts, {}).get("findings")
    if found is None:
        return None
    return list({f["message"]: f for f in found if f["severity"] == "error"}.values())
