"""Armbian's kernels as built: each branch's device trees and drivers.

For every linux-image-<branch>-<family> package the in-scope boards use, the
newest version in the apt index is fetched once (its linux-dtb package too),
reduced to what judging needs, and kept in cache/armbian/<package>_<version>
.json.gz. A version already cached is never fetched again, so a daily run
usually downloads nothing; when Armbian publishes a new kernel, one run pays
for it.

Per package the cache holds:
  boards   every dtb of the covered vendors: labels and compatible nodes, as the kernel
           cache does for mainline;
  drivers  compatibles this build supports, from, in order:
             modules.alias and modules.builtin.modinfo (the driver tables
             the build itself lists);
             the kernel image: a driver built in keeps its of_device_id table,
             compatible strings and all, in the image. Older kernels (vendor
             6.1) list few built-in drivers in modules.builtin.modinfo, and
             their Kconfig symbols are not mainline's, so this is the check
             that sees them. A string the kernel only looks a node up by,
             without a driver behind it, would count too: rare, and said on
             the Method page;
             the Kconfig symbol of the mainline source file that declares the
             compatible, checked against the package's config.
"""

from __future__ import annotations

import gzip
import io
import json
import lzma
import re
import sys
import tarfile
import urllib.error
import urllib.request
from pathlib import Path

from .net import urlopen

from .fdt import parse_dtb
from .fingerprint import armbian_code
from .kbuild import ALIAS_RE, kconfig_symbols, parse_config

APT_POOL = "https://apt.armbian.com/"
SCHEMA = 2  # 2: compatibles found in the kernel image (the code fingerprint decides reuse)


def _deb_data(blob: bytes) -> tarfile.TarFile:
    """The data.tar.* member of a .deb (an ar archive), opened."""
    if not blob.startswith(b"!<arch>\n"):
        raise ValueError("not a .deb")
    off = 8
    while off < len(blob):
        name = blob[off:off + 16].decode().strip().rstrip("/")
        size = int(blob[off + 48:off + 58].decode().strip())
        body = blob[off + 60:off + 60 + size]
        off += 60 + size + (size & 1)
        if name.startswith("data.tar"):
            if name.endswith(".xz"):
                return tarfile.open(fileobj=io.BytesIO(lzma.decompress(body)))
            if name.endswith(".gz"):
                return tarfile.open(fileobj=io.BytesIO(gzip.decompress(body)))
            return tarfile.open(fileobj=io.BytesIO(body))  # plain or let tarfile sniff
    raise ValueError("no data.tar in .deb")


# Armbian's own apt server, then a full mirror of it: the server has gone
# down whole (502 on every path, 2026-12-03) while the mirrors kept serving
APT_MIRRORS = ("https://apt.armbian.com/", "https://mirrors.dotsrc.org/armbian-apt/")


def _fetch(url: str, timeout: int = 300) -> bytes:
    urls = [url] + [m + url[len(APT_MIRRORS[0]):] for m in APT_MIRRORS[1:] if url.startswith(APT_MIRRORS[0])]
    for i, u in enumerate(urls):
        try:
            with urlopen(urllib.request.Request(u, headers={"User-Agent": "sbc-mainline/0.1"}), timeout=timeout) as r:
                return r.read()
        except (urllib.error.URLError, OSError):
            if i == len(urls) - 1:
                raise


def packages_index(packages_gz: Path) -> dict[str, dict]:
    """Package -> newest {"version", "filename"} for linux-image-* and linux-dtb-*."""
    best: dict[str, dict] = {}
    for stanza in gzip.decompress(packages_gz.read_bytes()).decode("utf-8", "replace").split("\n\n"):
        f = dict(l.split(": ", 1) for l in stanza.splitlines() if ": " in l and not l.startswith(" "))
        name = f.get("Package", "")
        if not name.startswith(("linux-image-", "linux-dtb-")):
            continue
        key = tuple(int(x) if x.isdigit() else -1 for x in re.split(r"[.\-]", f.get("Version", "0")))
        if name not in best or key > best[name]["_key"]:
            best[name] = {"version": f["Version"], "filename": f["Filename"], "_key": key}
    return best


PLATFORM_RE = re.compile(r"platform:(\S+)$")
# platform device names this kernel has a driver for (an MFD's RTC cell,
# rk808-rtc), module or built in; read by _built into this set
_PLATFORM: set[str] = set()


def _built(tar: tarfile.TarFile) -> tuple[dict[str, str], dict[str, str]]:
    """(compatible -> module or builtin, kernel config) from the image package."""
    files = {m.name.lstrip("./"): m for m in tar.getmembers() if m.isfile()}
    idx: dict[str, str] = {}
    _PLATFORM.clear()
    for name, m in files.items():
        if name.endswith("/modules.alias"):
            for line in tar.extractfile(m).read().decode("utf-8", "replace").splitlines():
                parts = line.split()
                if len(parts) == 3 and parts[0] == "alias" and (a := ALIAS_RE.match(parts[1])):
                    idx.setdefault(a.group(1), parts[2])
                elif len(parts) == 3 and parts[0] == "alias" and (p := PLATFORM_RE.match(parts[1])):
                    _PLATFORM.add(p.group(1))
        elif name.endswith("/modules.builtin.modinfo"):
            for rec in tar.extractfile(m).read().split(b"\0"):
                mod, _, rest = rec.decode("utf-8", "replace").partition(".alias=")
                if rest and (a := ALIAS_RE.match(rest)):
                    idx.setdefault(a.group(1), "builtin:" + mod)
                elif rest and (p := PLATFORM_RE.match(rest)):
                    _PLATFORM.add(p.group(1))
    config = next((m for n, m in files.items() if re.match(r"boot/config-", n)), None)
    cfg = parse_config(tar.extractfile(config).read().decode("utf-8", "replace")) if config is not None else {}
    return idx, cfg


def _image(tar: tarfile.TarFile) -> bytes | None:
    """The kernel image, uncompressed: plain Image, gzip, xz, or EFI zboot
    (an EFI stub wrapping a gzip or xz payload)."""
    m = next((m for m in tar.getmembers() if m.isfile() and re.search(r"boot/(vmlinuz|Image)", m.name)), None)
    if m is None:
        return None
    blob = tar.extractfile(m).read()
    if blob[:2] == b"MZ" and blob[4:8] == b"zimg":  # EFI zboot: payload offset and size at 8 and 12
        off, size = int.from_bytes(blob[8:12], "little"), int.from_bytes(blob[12:16], "little")
        blob = blob[off:off + size]
    if blob[:2] == b"\x1f\x8b":
        blob = gzip.decompress(blob)
    elif blob[:6] == b"\xfd7zXZ\x00":
        blob = lzma.decompress(blob)
    # An arm64 Image carries "ARM\x64" at byte 56. Anything else (zstd, a
    # format not handled here) would silently match nothing: say so, and the
    # other two checks carry on alone.
    if blob[56:60] != b"ARM\x64":
        from .log import warn
        warn(f"{m.name}: not an arm64 Image after decompressing (starts {blob[:4].hex()}); "
             "built-in drivers are not read from it")
        return None
    return blob


def in_image(image: bytes, compatible: str) -> bool:
    """A compatible as an of_device_id table holds it: NUL on both sides."""
    return b"\0" + compatible.encode() + b"\0" in image


def apply_overlays(dtb: bytes, dtbos: list[bytes]) -> bytes:
    """The tree with overlays applied, as a bootloader would (fdtoverlay)."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        base, out = Path(td) / "base.dtb", Path(td) / "out.dtb"
        base.write_bytes(dtb)
        paths = []
        for i, o in enumerate(dtbos):
            p = Path(td) / f"o{i}.dtbo"
            p.write_bytes(o)
            paths.append(str(p))
        subprocess.run(["fdtoverlay", "-i", str(base), "-o", str(out), *paths], check=True, capture_output=True, timeout=60)
        return out.read_bytes()


def _mapped(omap: bytes | None, overlay: str, dtb: bytes) -> str:
    """The overlay the Raspberry Pi firmware loads for this tree's chip: its
    overlay_map.dtb names a variant per chip (vc4-kms-v3d on bcm2711 is
    vc4-kms-v3d-pi4); an empty or missing entry keeps the name."""
    if not omap:
        return overlay
    import subprocess
    import tempfile
    try:
        roots = parse_dtb(dtb)["nodes"].get("/", {}).get("compatible", [])
        chip = next((c.split(",", 1)[1] for c in reversed(roots) if c.startswith("brcm,bcm")), None)
        if not chip:
            return overlay
        # the chip, then its base model (bcm2712d0 is a bcm2712)
        keys = list(dict.fromkeys([chip, re.match(r"bcm\d{4}", chip).group(0) if re.match(r"bcm\d{4}", chip) else chip]))
        with tempfile.TemporaryDirectory() as td:
            mp = Path(td) / "map.dtb"
            mp.write_bytes(omap)
            for k in keys:
                r = subprocess.run(["fdtget", "-t", "s", str(mp), "/" + overlay, k], capture_output=True, text=True, timeout=30)
                if r.returncode == 0:
                    return r.stdout.strip() or overlay
        return overlay
    except Exception:  # noqa: BLE001 - the plain name is the fallback
        return overlay


def _boards(tar: tarfile.TarFile, vendors: tuple[str, ...], overlays: tuple[str, ...] = (),
            board_overlays: tuple[tuple[str, str], ...] = ()) -> dict[str, dict]:
    """Each dtb of the vendors' directories, reduced; with the overlays the
    family's config.txt loads on every model applied first (Raspberry Pi's
    vc4-kms-v3d), where the package ships them and they apply. A board with
    overlays of its own (OVERLAY_PREFIX_BOARD: TaishanPi 3M's DSI screens)
    has each applied alone kept as a variant: the nodes it changes."""
    members = [m for m in tar.getmembers() if m.isfile()]
    own: dict[str, list[str]] = {}
    for stem, prefix in board_overlays:
        own.setdefault(stem, []).append(prefix)
    all_dtbo = {Path(m.name).stem: m for m in members if m.name.endswith(".dtbo")}
    # an overlay and its per-chip variants (vc4-kms-v3d-pi4)
    dtbos = {Path(m.name).stem: tar.extractfile(m).read() for m in members
             if m.name.endswith(".dtbo") and any(Path(m.name).stem == o or Path(m.name).stem.startswith(o + "-") for o in overlays)}
    omap = next((tar.extractfile(m).read() for m in members if m.name.endswith("overlays/overlay_map.dtb")), None)
    out = {}
    for m in members:
        n = m.name
        if n.endswith(".dtb") and any(f"/{v}/" in n for v in vendors):
            raw = tar.extractfile(m).read()
            applied: list[str] = []
            names = [_mapped(omap, o, raw) for o in overlays] if overlays else []
            names = [n for n in names if n in dtbos]
            use = [dtbos[n] for n in names]
            if use:
                try:
                    raw = apply_overlays(raw, use)
                    applied = names
                except Exception:  # noqa: BLE001 - an overlay that does not apply leaves the plain tree
                    pass
            try:
                t = parse_dtb(raw)
            except Exception:  # noqa: BLE001 - one odd dtb must not stop the rest
                continue
            nodes = {p: x for p, x in t["nodes"].items() if x["compatible"]}
            variants = {}
            for name in sorted(o for o in all_dtbo for pre in own.get(Path(n).stem, []) if o.startswith(pre + "-")):
                try:
                    v = parse_dtb(apply_overlays(raw, [tar.extractfile(all_dtbo[name]).read()]))
                except Exception:  # noqa: BLE001 - an overlay that does not apply is left out
                    continue
                delta = {p: x for p, x in v["nodes"].items() if x["compatible"] and nodes.get(p) != x}
                if delta:
                    variants[name] = {"nodes": delta, "labels": {k: p for k, p in v["labels"].items() if t["labels"].get(k) != p}}
            out[Path(n).stem] = {"model": t["model"], "root_compatible": t["nodes"].get("/", {}).get("compatible", []),
                                 "labels": t["labels"], **({"overlays": applied} if applied else {}),
                                 **({"variants": variants} if variants else {}), "nodes": nodes}
    return out


def build_package_cache(cache_dir: Path, image: str, pkgs: dict, kernel_tree: Path | None,
                        source_drivers: dict[str, list[str]], vendors: tuple[str, ...] = ("rockchip",),
                        force: bool = False, overlays: tuple[str, ...] = (),
                        board_overlays: tuple[tuple[str, str], ...] = ()) -> Path | None:
    """Fetch and reduce one linux-image package (and its linux-dtb), unless cached."""
    info = pkgs.get(image)
    dtb_name = image.replace("linux-image-", "linux-dtb-", 1)
    dtb = pkgs.get(dtb_name)
    if info is None or dtb is None:
        return None
    out = cache_dir / f"{image}_{info['version']}.json.gz"
    if not force and is_current(out):
        return out
    print(f"[armbian] fetching {image} {info['version']}", file=sys.stderr)
    img_tar = _deb_data(_fetch(APT_POOL + info["filename"]))
    raw, cfg = _built(img_tar)
    kimage = _image(img_tar)
    boards = _boards(_deb_data(_fetch(APT_POOL + dtb["filename"])), vendors, overlays, board_overlays)
    used = {c for b in boards.values() for ns in [b["nodes"]] + [v["nodes"] for v in b.get("variants", {}).values()]
            for n in ns.values() for c in n["compatible"]}
    drivers = {c: raw[c] for c in used if c in raw}
    if kimage:
        for c in used - set(drivers):
            if in_image(kimage, c):
                drivers[c] = "image"
    # drivers with no device table: their Kconfig symbol, from the mainline
    # tree's Makefiles, checked against this kernel's own config
    if cfg and kernel_tree is not None:
        for c in used - set(drivers):
            for f in source_drivers.get(c, []):
                syms = kconfig_symbols(kernel_tree, f)
                if syms and all(cfg.get(s) in ("y", "m") for s in syms):
                    drivers[c] = "config:" + "+".join(syms)
                    break
    m = re.search(r"__(\d+\.\d+(?:\.\d+)?(?:-rc\d+)?)-", info["filename"])
    data = {"schema": SCHEMA, "code": armbian_code(), "package": image, "version": info["version"], "kernel": m.group(1) if m else None,
            "overlays": list(overlays), "board_overlays": [list(x) for x in board_overlays],
            "platform": sorted(_PLATFORM),
            "drivers": dict(sorted(drivers.items())), "boards": boards}
    cache_dir.mkdir(parents=True, exist_ok=True)
    out.write_bytes(gzip.compress(json.dumps(data, sort_keys=True, separators=(",", ":")).encode(), mtime=0))
    for old in cache_dir.glob(f"{image}_*.json.gz"):  # only the current version is kept
        if old != out:
            old.unlink()
    print(f"[armbian] wrote {out.name}: {len(boards)} dtbs, {len(drivers)} compatibles built", file=sys.stderr)
    return out


def is_current(p: Path) -> bool:
    """Cached, and made by this code (any other is fetched and reduced again)."""
    try:
        return p.exists() and json.loads(gzip.decompress(p.read_bytes())).get("code") == armbian_code()
    except (OSError, ValueError):
        return False


def load(cache_dir: Path, image: str, version: str) -> dict | None:
    p = cache_dir / f"{image}_{version}.json.gz"
    return json.loads(gzip.decompress(p.read_bytes())) if p.exists() else None
