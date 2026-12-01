"""Minimal flattened device tree (DTB) reader.

Only what SBC Mainline needs: node paths, the string properties
``compatible`` and ``status``, and the ``__symbols__`` label table
(present when dtc is run with ``-@``).  No dependency on libfdt.
"""

from __future__ import annotations

import struct

FDT_MAGIC = 0xD00DFEED
FDT_BEGIN_NODE = 1
FDT_END_NODE = 2
FDT_PROP = 3
FDT_NOP = 4
FDT_END = 9


def _cstr(buf: bytes, off: int) -> tuple[str, int]:
    end = buf.index(b"\0", off)
    return buf[off:end].decode("ascii", "replace"), end + 1


def _strlist(raw: bytes) -> list[str]:
    return [s.decode("ascii", "replace") for s in raw.rstrip(b"\0").split(b"\0")] if raw else []


def parse_dtb(blob: bytes) -> dict:
    """Return ``{"nodes": {path: {"compatible": [...], "status": str}}, "labels": {label: path}, "model": str|None}``.

    ``status`` is normalised: a missing property means ``okay`` (DT spec),
    and the legacy spelling ``ok`` is folded into ``okay``.
    """
    (magic, _total, off_struct, off_strings, _rsv, _ver, _lc, _cpu, size_strings, size_struct) = struct.unpack_from(
        ">10I", blob, 0
    )
    if magic != FDT_MAGIC:
        raise ValueError("not a DTB (bad magic)")
    strings = blob[off_strings : off_strings + size_strings]

    nodes: dict[str, dict] = {}
    labels: dict[str, str] = {}
    model: str | None = None
    chassis: str | None = None
    stack: list[str] = []
    off = off_struct
    end = off_struct + size_struct
    while off < end:
        (tok,) = struct.unpack_from(">I", blob, off)
        off += 4
        if tok == FDT_BEGIN_NODE:
            name, off = _cstr(blob, off)
            off = (off + 3) & ~3
            path = "/" if not stack else (stack[-1].rstrip("/") + "/" + name)
            stack.append(path)
            nodes[path] = {"compatible": [], "status": "okay"}
        elif tok == FDT_END_NODE:
            stack.pop()
        elif tok == FDT_PROP:
            length, nameoff = struct.unpack_from(">II", blob, off)
            off += 8
            raw = blob[off : off + length]
            off = (off + length + 3) & ~3
            pname, _ = _cstr(strings, nameoff)
            cur = stack[-1]
            if cur == "/__symbols__":
                labels[pname] = raw.rstrip(b"\0").decode("ascii", "replace")
            elif pname == "compatible":
                nodes[cur]["compatible"] = _strlist(raw)
            elif pname == "model" and cur == "/":
                model = raw.rstrip(b"\0").decode("utf-8", "replace")
            elif pname == "chassis-type" and cur == "/":
                # handset, laptop, tablet, embedded...: what the board is
                chassis = raw.rstrip(b"\0").decode("utf-8", "replace")
            elif pname == "status":
                st = raw.rstrip(b"\0").decode("ascii", "replace")
                nodes[cur]["status"] = "okay" if st == "ok" else st
        elif tok == FDT_NOP:
            continue
        elif tok == FDT_END:
            break
        else:
            raise ValueError(f"bad FDT token {tok:#x} at {off - 4:#x}")

    # Drop dtc bookkeeping nodes from the result.
    for meta in ("/__symbols__", "/__fixups__", "/__local_fixups__"):
        for p in [p for p in nodes if p == meta or p.startswith(meta + "/")]:
            del nodes[p]
    return {"nodes": nodes, "labels": labels, "model": model, "chassis": chassis}
