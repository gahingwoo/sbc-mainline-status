"""Runs inside the check page's worker (worker.mjs): finds what the reader's
file includes, among the reader's other files and the kernel files the site
serves, and hands the file to socc."""

import inspect
import io
import json
import posixpath
import re
import zipfile

from socc.api import SourceError, check_source

DTS = "arch/arm64/boot/dts/"
BEFORE, AFTER = 1, 4  # lines of the source shown around a finding's
kernel = {}  # path in the kernel tree -> text

# A socc that can leave out what is missing and check the rest is asked to; an
# older one refuses the file.
GO_ON = {"skip_missing": True} if "skip_missing" in inspect.signature(check_source).parameters else {}
MISSING = ("labels", "includes", "macros")
_NO_FILE = re.compile(r"(\S+): no such file$")
_NO_LABEL = re.compile(r"Label or path &(\S+) not found")


def add_pack(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for name in z.namelist():
            kernel[name] = z.read(name).decode("utf-8", "replace")


def text_of(others):
    return {n: bytes(d).decode("utf-8", "replace") for n, d in others}


def finder(own, vendor):
    """What an #include names: a file of the reader's first, which stands in
    the chip maker's directory, then one of the kernel's."""
    here = f"{DTS}{vendor}/" if vendor else ""

    def include(wanted, current, kind):
        base = posixpath.basename(wanted)
        if base in own:
            return base, own[base]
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

    return include


def around(text, line):
    """[number, text] of the lines around one, to the end of its block."""
    lines = text.splitlines()
    out = [[n, lines[n - 1].expandtabs(4)[:200]] for n in range(max(1, line - BEFORE), min(len(lines), line + AFTER) + 1)]
    end = next((i for i, (n, s) in enumerate(out) if n >= line and s.startswith("}")), len(out))
    return out[:end + 1]


def missing(names):
    """What was not found, by kind; None if nothing is said to be."""
    got = {k: [str(n) for n in names(f"missing_{k}") or ()] for k in MISSING}
    return got if any(got.values()) else None


def refused(e):
    """{"error": text, "missing": what it is about}."""
    lacks = missing(lambda k: getattr(e, k, None))
    if not lacks:
        file, label = _NO_FILE.search(str(e)), _NO_LABEL.search(str(e))
        lacks = missing({"missing_labels": label and [label[1]], "missing_includes": file and [file[1]]}.get)
    return {"error": str(e), "missing": lacks}


def check(name, data, others, vendor):
    """JSON: {"result": ...} or what refused() gives."""
    raw, own = bytes(data), text_of(others)
    try:
        result = check_source(raw, name, include=finder(own, vendor), **GO_ON)
    except SourceError as e:
        return json.dumps(refused(e))
    result["missing"] = missing(result.get)
    if result["missing"]:  # which the page says itself, in the reader's language
        result["findings"] = [f for f in result["findings"] if f["code"] != "SE-002"]
    for f in result["findings"]:
        where, line = f.get("file"), f.get("line")
        text = raw.decode("utf-8-sig", "replace") if where == name else own.get(where, kernel.get(where))
        if text and line:
            f["context"] = around(text, line)
    return json.dumps({"result": result})
