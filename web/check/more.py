"""What the check page shows below socc's findings, and what the board pages
have of it: devices that claim the same addresses or the same interrupt, the
pads a Rockchip board uses, and what differs from mainline's own tree of the
board. Used in the check page's worker and, when the site is built, by
sbcml/soccmore.py, so that both name a finding alike.

Each part takes from socc what it needs when it is asked for: with a socc that
no longer has it, that part answers with nothing and the page does not show it.
"""

import io
import json
import re
import zipfile

from site_check import finder, text_of

ERRORS = ("FATAL", "CRITICAL", "ERROR")
MOST = 400  # differences sent to the page
_model = {}  # what start() made, for the parts after it
_boards = {}  # chip maker -> its board files, and what the site knows of them


def read(name, raw, include, keep=False):
    """The tree of a .dts or .dtb, and the file and line of each of its lines.
    keep: with the nodes a source marks /omit-if-no-ref/."""
    from socc.commands._shared import detect_soc
    from socc.cpp import Preprocessor
    from socc.parser import dts_to_soc, parse_dts

    if raw[:4] == b"\xd0\x0d\xfe\xed":
        from socc.fdt import dtb_to_dts
        text, origin = dtb_to_dts(raw), []
    else:
        text, origin = Preprocessor(include).run(name, raw.decode("utf-8-sig"))
    model = dts_to_soc(parse_dts(text.replace("/omit-if-no-ref/", "") if keep else text), "unknown")
    model.name = detect_soc(model, name)
    return model, text, origin


# ---- addresses and interrupts ------------------------------------------------

def api_socs():
    """The SoCs on whose mainline boards socc's conflicts were looked up."""
    from socc import api
    return getattr(api, "ANALYZE_TESTED_SOCS", api.TESTED_SOCS)


def conflicts(model, place=lambda path: None):
    """{"findings", "shared", "undecoded"}, or None for a SoC socc was not
    tried on: there these say too much that is not so."""
    if model.name not in api_socs():
        return None
    found, shared, undecoded, ran = [], [], [], 0

    def add(kind, issue, paths):
        found.append({
            "kind": kind, "code": issue.rule_id, "severity": "error" if issue.severity in ERRORS else "warning",
            "message": issue.description, "suggestion": issue.suggestion, "key": " ".join([issue.rule_id, *sorted(paths)]),
            "nodes": [[p, *(place(p) or ("", 0))] for p in paths]})

    try:
        from socc.memmap import check_memory
        report = check_memory(model)
        for i in report.issues:
            add("memory", i, [r.node_path for r in (i.node_a, i.node_b) if r])
        undecoded = list(report.undecoded)
        ran += 1
    except (ImportError, AttributeError):
        pass
    try:
        from socc.irqcheck import check_irq
        report = check_irq(model)
        for i in report.issues:
            add("interrupt", i, [p for _, p in i.nodes])
        shared = [{"line": s.irq_key, "reason": s.reason, "nodes": [p for _, p in s.nodes]} for s in report.shared]
        ran += 1
    except (ImportError, AttributeError):
        pass
    return {"findings": found, "shared": shared, "undecoded": undecoded} if ran == 2 else None


# ---- pads --------------------------------------------------------------------

def pads(model):
    """[pad, function, direction, pull, drive strength, users], by bank and
    pin; None for a SoC of another maker."""
    try:
        from socc.visualize.pinmap import rockchip_board_pads
    except ImportError:
        return None
    if not model.is_built_on("rockchip"):
        return None
    got = rockchip_board_pads(model)
    order = sorted(got, key=lambda n: (int(got[n]["bank"]), int(got[n]["pin"])))
    return [[n, *(got[n].get(k, "") for k in ("function", "direction", "bias", "drive_strength", "peripheral"))] for n in order]


# ---- mainline's own tree of the board ------------------------------------------

_HEX = re.compile(r"(^|-)(reg|ranges|offset|mask)$")


def shown(prop, value):
    """A property's value as a device tree source has it, or nearly."""
    if value is None or value is True:
        return ""
    values = value if isinstance(value, list) else [value]
    if all(isinstance(v, str) and not v.startswith(("&", "/")) for v in values):
        return ", ".join(f'"{v}"' for v in values)[:300]
    number = hex if _HEX.search(prop) else str
    return "<" + " ".join(number(v) if type(v) is int else str(v) for v in values)[:300] + ">"


def differences(theirs, model):
    """Nodes and properties of model that mainline's tree has otherwise."""
    try:
        from socc.smartdiff import diff_trees
        entries = diff_trees(theirs, model)
    except (ImportError, AttributeError):
        return None
    rows = [[e.kind.lower(), e.path, e.prop or "", shown(e.prop or "", e.value_a), shown(e.prop or "", e.value_b)] for e in entries]
    return {"total": len(rows), "entries": rows[:MOST], "all": rows}


def chips(board, model):
    """[kind, path, mainline's chip, this tree's] on I2C, SPI and the like."""
    try:
        from socc.boards import compare
        return [list(d) for d in compare(board, model)]
    except (ImportError, AttributeError):
        return None


def add_boards(vendor, raw, about="{}"):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        _boards[vendor] = {n: z.read(n) for n in z.namelist()}, json.loads(about)


def pick(boards, name):
    """Of the boards with one root compatible, the one the file is named for."""
    stem = name.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return next((b for b in boards if b["id"] == stem), boards[0])


# ---- the worker's side ---------------------------------------------------------

def start(name, data, others, vendor):
    """Read the file again for the parts that follow. Not done with the check:
    its result does not wait for this."""
    _model.clear()
    raw, own = bytes(data), text_of(others)
    model, text, origin = read(name, raw, finder(own, vendor))
    lines = text.split("\n")
    # a .dtb made for overlays (dtc -@) names every labelled node, and keeps
    # those the source says to leave out if nothing refers to them
    _model.update(model=model, name=name, symbols=not origin and b"__symbols__\0" in raw, place=lambda path: _place(path, model, lines, origin, name))


def _place(path, model, lines, origin, name):
    """File and line of a node, as socc says it for its findings."""
    try:
        from socc.api import _line_of
        from socc.cpp import Result
        got = _line_of(model.nodes[path], model, Result("", origin), lines, name) if origin else None
        return got and got[:2]
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        return None


def part(what, *args):
    """JSON of one part, or null."""
    model = _model["model"]
    if what == "conflicts":
        got = conflicts(model, _model["place"])
    elif what == "pads":
        got = pads(model)
    else:
        compatible, vendor, bsp = args
        files, about = _boards[vendor]
        board = pick([b for b in about[compatible] if b["dts"] in files], _model["name"])
        # a vendor kernel's tree differs all over, which says nothing
        tree = None if bsp else differences(read(board["dts"], files[board["dts"]], finder({}, vendor), _model["symbols"])[0], model)
        # chips by bus and address: two buses of one name can be taken for
        # another, so one that differs has to differ in the trees as well
        differ = {e[1] for e in (tree or {}).get("all", ())}
        got = {"id": board["id"], "model": board["model"], "dts": board["dts"], "tree": tree, "vendor": bool(bsp), "chips": [
            c for c in chips(board, model) or () if not tree or any((c[1] + "/").startswith(p + "/") for p in differ)]}
        if got["tree"]:
            del got["tree"]["all"]
    return json.dumps(got)
