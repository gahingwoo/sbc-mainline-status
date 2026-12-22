"""The check page: socc on the reader's own device tree, in the browser.

The page (web/check/) runs the socc of the board pages (socc.py) on Pyodide,
all of it served by the site. It needs three things, and each has more than
one place to come from, so that no single server's outage takes a published
page away:

- Pyodide, at a fixed version and hashes: two CDNs, then the site itself.
- socc's wheel: PyPI, then the site itself.
- one zip per chip maker with the files a board .dts includes, at the release
  the board pages show (the browser has no kernel tree): the site itself, then
  made again from the kernel. Git keeps their hashes only.

Pyodide stays at its version: nothing but this site has to work with it. A
socc that asks for a newer Python than PYTHON is passed over (socc.newest).
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from .fingerprint import source_tree
from .log import warn
from .socc import Refused, _write, fetch, published, run, save, wheel

PYODIDE, PYTHON = "314.0.8", "3.14.2"
PYODIDE_FILES = {
    "pyodide.mjs": "1bb8cc14f9405aaa7cd4e00c12edd0a8539de9cc026618d6ee5a9663f367dc70",
    "pyodide.asm.mjs": "22514b8be6980e28a02c8b1d6387ce8dfe666fc4edf8d547cff5dce29ff4d972",
    "pyodide.asm.wasm": "e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329",
    "python_stdlib.zip": "2bd3394a145bfbbe5bbc9d9d6ab9136abbb986c6fef6c142b3a2962227aa5c28",
    # the lock file names the two packages socc needs and the hash of each
    "pyodide-lock.json": "5dc2fc119108bc148c7457dc86e7675b5c87e1cafd420b9c34c1eaef7b36c010",
    "pyyaml-6.0.3-cp314-cp314-pyemscripten_2026_0_wasm32.whl": "a05d2a48c13ed72a8c60c73b30b753a25c3a591bb66c15428b7e95e69a9e806f",
    "click-8.3.1-py3-none-any.whl": "d3118144289833a6a3868e953a63a57f6166b33497e1cbe6231423de27465f78",
}
WEB = Path(__file__).parent.parent / "web/check"
TRIAL_TIME = 300  # seconds for Pyodide to start and check two trees; it takes about five

# One pad for two enabled devices, in a tree that includes nothing.
CONFLICT = """/dts-v1/;
/ { compatible = "a,b", "rockchip,rk3588";
 pinctrl { compatible = "rockchip,rk3588-pinctrl"; p: p { };
  g1: g1 { rockchip,pins = <1 2 1 &p>; }; g2: g2 { rockchip,pins = <1 2 3 &p>; }; };
 one@1 { reg = <1>; compatible = "a,one"; pinctrl-0 = <&g1>; };
 two@2 { reg = <2>; compatible = "a,two"; pinctrl-0 = <&g2>; }; };
"""

DTS = "arch/arm64/boot/dts/"
PREFIXES = "scripts/dtc/include-prefixes/"
# headers of no one chip, which a board's own file may add
COMMON_BINDINGS = ("gpio", "input", "interrupt-controller", "leds", "media", "net", "phy", "regulator",
                   "sound", "thermal", "usb")
_INCLUDE = re.compile(r'^[ \t]*(?:#[ \t]*include|/include/)[ \t]*([<"])([^>"\n]+)[>"]', re.M)



def code() -> str:
    """Fingerprint of all that decides how the page works."""
    parts = [source_tree(Path(__file__).read_text())] + [f.read_text() for f in [*sorted(WEB.iterdir()), *(Path(__file__).with_name(n) for n in ("webcheck.mjs", "pycompile.mjs"))]]
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()


def pyodide(work: Path) -> Path:
    dst = work / f"pyodide-{PYODIDE}"
    for name, sha256 in PYODIDE_FILES.items():
        fetch(dst / name, sha256, [f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE}/full/{name}",
                                   f"https://unpkg.com/pyodide@{PYODIDE}/{name}", published(f"{dst.name}/{name}")])
    return dst


def _fast_names(data: dict) -> dict[str, tuple[str, str]]:
    """What is served in place of Python's library and socc's wheel: which ->
    name and hash."""
    return {k: (f"{k}-{h[:10]}.zip", h) for k, h in (data.get("fast") or {}).items()}


def make_fast(work: Path, whl: Path) -> dict[str, str]:
    """Python's library and socc compiled, without what the page cannot reach
    (pycompile.mjs), into work/check: a visitor's browser would take longer to
    compile them than to do the check. Which -> its hash."""
    with tempfile.TemporaryDirectory() as td:
        made = {"python": Path(td) / "python", "socc": Path(td) / "socc"}
        subprocess.run(["node", str(Path(__file__).with_name("pycompile.mjs")), str(pyodide(work)), str(whl), *map(str, made.values()),
                        str(WEB / "check.py"), str(WEB / "more.py")], check=True, capture_output=True, timeout=TRIAL_TIME)
        out = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in made.items()}
        for k, (name, _) in _fast_names({"fast": out}).items():
            _write(work / "check" / name, made[k].read_bytes())
    return out


# ---- the files a board includes ----------------------------------------------

def _resolve(kernel: Path, name: str, current: Path, quoted: bool) -> Path | None:
    for d in ([current.parent] if quoted else []) + [kernel / "include", kernel / PREFIXES]:
        if (d / name).is_file():
            # through include-prefixes, but a header that is a link itself
            # (linux-event-codes.h) keeps the name it is included by
            return (d / name).parent.resolve() / Path(name).name
    return None


def includes(kernel: Path, vendor: str) -> dict[str, bytes]:
    """Every file the vendor's trees include, by its path in the kernel, all
    the vendor's own .dtsi, and the headers of no one chip."""
    kernel = kernel.resolve()
    todo = [p for p in (kernel / DTS / vendor).rglob("*.dts*") if p.suffix in (".dts", ".dtsi")]
    keep = {p for p in todo if p.suffix == ".dtsi"}
    keep |= {p for d in COMMON_BINDINGS for p in (kernel / "include/dt-bindings" / d).glob("*.h")}
    todo += [p for p in keep if p.suffix == ".h"]
    seen = set(todo)
    while todo:
        p = todo.pop()
        for q, name in _INCLUDE.findall(p.read_text(errors="replace")):
            hit = _resolve(kernel, name, p, q == '"')
            if hit:
                keep.add(hit)
                if hit not in seen:
                    seen.add(hit)
                    todo.append(hit)
    return {str(p.relative_to(kernel)): p.read_bytes() for p in sorted(keep)}


def pack(files: dict[str, bytes]) -> bytes:
    """A zip that is the same for the same files."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, raw in sorted(files.items()):
            z.writestr(zipfile.ZipInfo(name), raw, zipfile.ZIP_DEFLATED, 9)
    return buf.getvalue()


def _pack_name(vendor: str, sha256: str) -> str:
    return f"{vendor}-{sha256[:10]}.zip"


def make_packs(work: Path, kernel: Path, boards) -> dict[str, str]:
    """A zip in work/check for each chip maker; maker -> its hash."""
    out = {}
    for v in sorted({b.removeprefix(DTS).split("/")[0] for b in boards}):
        raw = pack(includes(kernel, v))
        out[v] = hashlib.sha256(raw).hexdigest()
        _write(work / "check" / _pack_name(v, out[v]), raw)
    return out


def prepare(root: Path, work: Path, data: dict, checkout) -> None:
    """Have in work all that the page needs for what is online (data)."""
    pyodide(work)
    wheel(work, data["wheel"])
    try:
        for v, sha256 in data["packs"].items():
            name = _pack_name(v, sha256)
            fetch(work / "check" / name, sha256, [published(name)])
    except OSError:
        if not checkout:
            raise
        packs = make_packs(work, checkout(data["tag"]), data["boards"])
        if packs != data["packs"]:  # another zlib
            data["packs"] = packs
            save(root, data)
    try:
        for name, sha256 in _fast_names(data).values():
            fetch(work / "check" / name, sha256, [published(name)])
    except OSError:
        if checkout:  # render does without
            data["fast"] = make_fast(work, wheel(work, data["wheel"]))
            save(root, data)


def load(root: Path, work: Path, data: dict) -> bool:
    """Whether publish has what it needs; if not, the site goes without the
    check page."""
    if "packs" not in data:
        return False  # not made yet
    try:
        prepare(root, work, data, None)
        return True
    except Exception as ex:  # noqa: BLE001 - the rest of the site does not need it
        warn(f"the check page is left out: {type(ex).__name__}: {ex}")
        return False


def summarise(boards: dict) -> dict:
    """soc -> how many boards, and on how many of them each finding is; a
    finding on one board alone is not kept: it says nothing about others."""
    out: dict[str, dict] = {}
    for r in boards.values():
        if "findings" not in r:
            continue
        s = out.setdefault(r["soc"], {"boards": 0, "findings": {}})
        s["boards"] += 1
        for key in {f'{f["code"]} {f["location"]}' for f in r["findings"]}:
            s["findings"][key] = s["findings"].get(key, 0) + 1
    for s in out.values():
        s["findings"] = {k: n for k, n in sorted(s["findings"].items()) if n > 1}
    return dict(sorted(out.items()))


def publish(work: Path, data: dict, boards: list[dict], dst: Path, more: dict | None = None) -> str:
    """Put runtime, wheel and packs into dst, the page's assets; return the
    name of the index its script starts from. What can change has its version
    or hash in its name: a browser may keep it and never mixes two.
    more: what else goes into that index (soccmore.publish)."""
    shutil.copytree(pyodide(work), dst / f"pyodide-{PYODIDE}")
    whl = wheel(work, data["wheel"])
    shutil.copy(whl, dst)
    # compiled, or as their makers have them if that is not to be had
    fast = {k: name for k, (name, _) in _fast_names(data).items() if (work / "check" / name).exists()}
    for name in fast.values():
        shutil.copy(work / "check" / name, dst)
    index = {"tag": data["tag"], "pyodide": f"pyodide-{PYODIDE}", "python": fast.get("python") or f"pyodide-{PYODIDE}/python_stdlib.zip",
             "wheel": fast.get("socc") or whl.name, "packs": {}, "socs": summarise(data["boards"]),
             "boards": {b["compatible"][0]: [b["id"], b["model"] or b["id"]] for b in reversed(boards) if b["compatible"]}, **(more or {})}
    for v, sha256 in data["packs"].items():
        shutil.copy(work / "check" / _pack_name(v, sha256), dst)
        with zipfile.ZipFile(dst / _pack_name(v, sha256)) as z:
            own = f"{DTS}{v}/"
            index["packs"][v] = {"file": _pack_name(v, sha256), "names": [n.removeprefix(own) for n in z.namelist() if n.startswith(own)]}
    raw = json.dumps(index, ensure_ascii=False, separators=(",", ":")).encode()
    name = f"index-{hashlib.sha256(raw).hexdigest()[:10]}.json"
    (dst / name).write_bytes(raw)
    return name


def trial(work: Path, whl: Path, kernel: Path, new: dict) -> dict[str, str]:
    """Refuse a socc that the page cannot use, or that finds something else
    there than on the command line: the page's own worker, under node, checks
    a board without errors and a tree with a pad conflict. Returns the packs
    it was tried with; new["fast"] is what it was compiled to."""
    clean = next((b for b, r in sorted(new["boards"].items()) if "findings" in r
                  and not any(f["severity"] == "error" for f in r["findings"])), None)
    dst = work / "check-trial"
    dst.mkdir(parents=True, exist_ok=True)
    conflict = dst / "conflict.dts"
    conflict.write_text(CONFLICT)
    trees = [conflict] + ([kernel / clean] if clean else [])
    want = [run(kernel, [str(conflict)], whl).get(str(conflict), {}).get("findings")] + ([new["boards"][clean]["findings"]] if clean else [])
    if not any(f["severity"] == "error" for f in want[0] or []):
        raise Refused("it does not find two devices on one pad")
    packs = make_packs(work, kernel, new["boards"])
    key = lambda fs: sorted(json.dumps([f[k] for k in ("code", "severity", "message", "location")]) for f in fs)  # noqa: E731

    def fails(fast: dict) -> str | None:
        """Why the page is not to go online with these files."""
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(WEB, dst)
        conflict.write_text(CONFLICT)
        index = publish(work, {**new, "packs": packs, "fast": fast}, [], dst)
        try:
            out = subprocess.run(["node", str(Path(__file__).with_name("webcheck.mjs")), str(dst / index), *map(str, trees)],
                                 capture_output=True, text=True, timeout=TRIAL_TIME)
            got = json.loads(out.stdout.strip().split("\n")[-1])
            failed = next((a["message"] for a in got if a["type"] == "failed"), None)
        except subprocess.TimeoutExpired:
            failed = f"no answer in {TRIAL_TIME} seconds"
        except (ValueError, KeyError, TypeError):
            failed = out.stderr[-300:]
        if failed is not None:
            return f"the check page does not run with it: {failed}"
        for tree, a, w in zip(trees, got, want):
            if a.get("type") != "result" or not a["result"]["tested"] or key(a["result"]["findings"]) != key(w):
                return f"the check page finds something else in {tree.name} than the command line: {json.dumps(a)[:300]}"
        return None

    try:
        new["fast"] = make_fast(work, whl)
        why = fails(new["fast"])
    except subprocess.SubprocessError as ex:
        why = str(getattr(ex, "stderr", ex))[-300:]
    if why:  # not socc's fault as long as its own files work
        warn(f"the check page starts more slowly, its compiled files are of no use: {why}")
        new["fast"] = {}
        why = fails({})
    if why:
        raise Refused(why)
    return packs
