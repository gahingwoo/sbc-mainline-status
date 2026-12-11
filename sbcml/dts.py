"""Compile board .dts files the way the kernel does, then read the DTB.

cpp + dtc resolve ``#include``, ``&label { }`` overrides and
``/delete-node/``, so the result is the board's final tree, not our
guess at it.
"""

from __future__ import annotations

import re
import struct
import subprocess
import tempfile
from pathlib import Path

from .fdt import parse_dtb

# `cc -E` rather than `cpp`: clang's cpp driver mishandles -o, `cc -E` works on gcc and clang.


def compile_dts(kernel: Path, dts: Path) -> dict:
    with tempfile.TemporaryDirectory() as td:
        pp = Path(td) / "board.pp"
        dtb = Path(td) / "board.dtb"
        subprocess.run(
            ["cc", "-E", "-nostdinc", "-undef", "-D__DTS__", "-x", "assembler-with-cpp",
             "-I", str(kernel / "scripts/dtc/include-prefixes"),
             "-I", str(dts.parent),
             str(dts), "-o", str(pp)],
            check=True, capture_output=True, text=True,
        )
        subprocess.run(["dtc", "-q", "-@", "-I", "dts", "-O", "dtb", "-o", str(dtb), str(pp)],
                       check=True, capture_output=True, text=True)
        blob = dtb.read_bytes()
        tree = parse_dtb(blob)
    tree["root_compatible"] = tree["nodes"].get("/", {}).get("compatible", [])
    wiring(blob, tree["nodes"])
    return tree


# a vendor's sound card, whose links say which DAI feeds which codec:
# Amlogic's, Qualcomm's, MediaTek's (mediatek,mt8195_mt6359)
CARD = re.compile(r"sound-card|sndcard|(^| )mediatek,mt\d+[-_]mt\d+")


def wiring(blob: bytes, nodes: dict) -> None:
    """What the board wires a device to, kept on the nodes the scan keeps
    (those with a compatible): "phys", the devices whose PHYs it uses, its own
    and its compatible-less children's (a PCIe root port's); "speed", a USB
    controller held to USB 2 ("maximum-speed" below super-speed, TI's
    "ti,usb2-only"); "role", "peripheral" for a USB controller the board
    runs as a gadget only (dr_mode); "dais", on a vendor sound card, the
    devices its links name (sound-dai, MediaTek's mediatek,platform). A board
    that gives a shared PHY to PCIe, or caps a USB 3 controller at high
    speed, has no USB 3 there; a card with no link to the HDMI encoder plays
    no HDMI audio (judge.py)."""
    (_m, _t, off_struct, off_strings, _r, _v, _l, _c, size_strings, size_struct) = struct.unpack_from(">10I", blob, 0)
    strings = blob[off_strings:off_strings + size_strings]
    by_phandle, cells, raw_phys, stack = {}, {}, [], []
    dai_cells, raw_dais = {}, []
    off, end = off_struct, off_struct + size_struct
    while off < end:
        (tok,) = struct.unpack_from(">I", blob, off)
        off += 4
        if tok == 1:
            e = blob.index(b"\0", off)
            name = blob[off:e].decode("ascii", "replace")
            off = (e + 1 + 3) & ~3
            stack.append("/" if not stack else stack[-1].rstrip("/") + "/" + name)
        elif tok == 2:
            stack.pop()
        elif tok == 3:
            length, nameoff = struct.unpack_from(">II", blob, off)
            raw = blob[off + 8:off + 8 + length]
            off = (off + 8 + length + 3) & ~3
            pname = strings[nameoff:strings.index(b"\0", nameoff)].decode("ascii", "replace")
            cur = stack[-1]
            if pname == "phandle" and length == 4:
                by_phandle[struct.unpack(">I", raw)[0]] = cur
            elif pname == "#phy-cells" and length == 4:
                cells[cur] = struct.unpack(">I", raw)[0]
            elif pname == "phys" and length >= 4:
                raw_phys.append((cur, raw))
            elif pname == "#sound-dai-cells" and length == 4:
                dai_cells[cur] = struct.unpack(">I", raw)[0]
            elif pname in ("sound-dai", "mediatek,platform") and length >= 4:
                raw_dais.append((cur, pname, raw))
            elif pname == "maximum-speed" and cur in nodes:
                sp = raw.rstrip(b"\0").decode("ascii", "replace")
                if sp in ("high-speed", "full-speed", "low-speed"):
                    nodes[cur]["speed"] = sp
            elif pname == "ti,usb2-only" and cur in nodes:
                nodes[cur]["speed"] = "high-speed"
            elif pname == "dr_mode" and cur in nodes and raw.rstrip(b"\0") == b"peripheral":
                nodes[cur]["role"] = "peripheral"
        elif tok == 9:
            break

    def device(path):
        # a PHY given as a port or link child (usb2phy's otg-port, a SerDes
        # link) is its device's; so is a root port's use of one
        while path != "/" and not (nodes.get(path) or {}).get("compatible"):
            path = path.rsplit("/", 1)[0] or "/"
        return path
    for path, raw in raw_phys:
        vals = struct.unpack(f">{len(raw) // 4}I", raw)
        i, owner, types = 0, device(path), []
        while i < len(vals):
            target = by_phandle.get(vals[i])
            if target is None or target not in cells:
                break
            d = device(target)
            if owner in nodes and d not in nodes[owner].setdefault("phys", []):
                nodes[owner]["phys"].append(d)
            types.append(vals[i + 1] if cells[target] == 1 and i + 1 < len(vals) else None)
            i += 1 + cells[target]
        # every PHY it takes is typed PHY_TYPE_USB2 (dt-bindings/phy/phy.h):
        # a USB 2 port of a PHY that also has a USB 3 one, which the board
        # gave elsewhere (OpenWrt One's xHCI, its u3port0 PCIe's)
        if path in nodes and types and all(t == 3 for t in types):
            nodes[path].setdefault("speed", "high-speed")
    cards = [p for p, n in nodes.items() if CARD.search(" ".join(n.get("compatible") or []))]
    for card in cards:
        nodes[card]["dais"] = []
    for path, pname, raw in raw_dais:
        card = next((c for c in cards if path == c or path.startswith(c + "/")), None)
        if card is None:
            continue
        vals = struct.unpack(f">{len(raw) // 4}I", raw)
        i = 0
        while i < len(vals):
            target = by_phandle.get(vals[i])
            if target is None:
                break
            d = device(target)
            if d not in nodes[card]["dais"]:
                nodes[card]["dais"].append(d)
            if pname != "sound-dai":
                i += 1  # phandles only
            elif target in dai_cells:
                i += 1 + dai_cells[target]
            else:
                break


def board_dts_files(kernel: Path, vendor: str, soc_prefixes: list[str]) -> list[Path]:
    """Board .dts files of a vendor directory; "*" in soc_prefixes means all of them."""
    d = kernel / "arch/arm64/boot/dts" / vendor
    if "*" in soc_prefixes:
        return sorted(d.glob("*.dts"))
    return sorted(p for p in d.glob("*.dts") if any(p.name.startswith(s + "-") for s in soc_prefixes))
