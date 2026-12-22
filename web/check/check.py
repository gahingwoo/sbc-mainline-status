"""Runs inside the check page's worker (worker.mjs): finds what the reader's
file includes, among the reader's other files and the kernel files the site
serves, and hands the file to socc."""

import io
import json
import posixpath
import zipfile

from socc.api import SourceError, check_source

DTS = "arch/arm64/boot/dts/"
kernel = {}  # path in the kernel tree -> text


def add_pack(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for name in z.namelist():
            kernel[name] = z.read(name).decode("utf-8", "replace")


def check(name, data, others, vendor):
    """JSON: {"result": ...} or {"error": text}."""
    here = f"{DTS}{vendor}/" if vendor else ""
    own = {n: bytes(d).decode("utf-8", "replace") for n, d in others}

    def include(wanted, current, kind):
        base = posixpath.basename(wanted)
        if base in own:
            return base, own[base]
        # a file of the reader's stands in the chip maker's directory
        folder = posixpath.dirname(current) if "/" in current else here
        places = [posixpath.join(folder, wanted)] if kind == '"' else []
        places += [f"include/{wanted}"]
        for prefix in ("arm64", "arm"):
            if wanted.startswith(prefix + "/"):
                places.append(f"arch/{prefix}/boot/dts/{wanted[len(prefix) + 1:]}")
        for p in map(posixpath.normpath, places):
            if p in kernel:
                return p, kernel[p]
        return None

    try:
        return json.dumps({"result": check_source(bytes(data), name, include=include)})
    except SourceError as e:
        return json.dumps({"error": str(e)})
