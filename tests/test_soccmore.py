import gzip
import importlib.util
import json
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from sbcml import render, socc, soccmore, webcheck
from sbcml.render import Site, T

A, B = "/soc/timer@1", "/soc/timer@2"
CLASH = {"kind": "interrupt", "code": "IRQ-C01", "severity": "error", "message": "<b>", "suggestion": "s",
         "key": f"IRQ-C01 {A} {B}", "nodes": [[A, "", 0], [B, "", 0]]}


def results(boards: dict, **more) -> dict:
    return {"key": "k", "tag": "v9.9", "socc": "1.2.3", "examples": True, "packs": {}, "held": [], "known": [],
            "boards": {b: {"soc": soc, "conflicts": c, "pads": None} for b, (soc, c) in boards.items()}, **more}


# A socc with only what check.py and more.py import, decided by the board's text.
FAKE = {
    "socc/__init__.py": "__version__ = '9.9'\n",
    "socc/api.py": """
TESTED_SOCS = {'rk3588'}
class SourceError(ValueError): pass
def check_source(raw, name, include=None):
    bad = b'i2c1m0' in raw
    return {'findings': [], 'summary': {'error': int(bad)}}
""",
    "socc/commands/__init__.py": "", "socc/commands/_shared.py": "def detect_soc(model, name): return 'rk3588'\n",
    "socc/cpp.py": "class Preprocessor:\n    def __init__(self, include): pass\n    def run(self, name, text): return text, [(name, 1)]\n",
    "socc/parser.py": """
import os, time
class Model:
    def is_built_on(self, vendor): return False
def parse_dts(text):
    if 'crash' in text: os._exit(3)
    if 'raise' in text: raise ValueError('no')
    return text
def dts_to_soc(tree, soc): return Model()
""",
    "socc/memmap.py": "import types\ndef check_memory(model): return types.SimpleNamespace(issues=[], undecoded=[])\n",
    "socc/irqcheck.py": """
import types
def check_irq(model):
    issue = types.SimpleNamespace(rule_id='IRQ-C01', severity='CRITICAL', description='d', suggestion='s', nodes=[('b', '/b'), ('a', '/a')])
    return types.SimpleNamespace(issues=[issue], shared=[])
""",
}


class Run(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.work, self.kernel = self.root / "work", self.root / "k"
        whl = self.root / "socc.whl"
        with zipfile.ZipFile(whl, "w") as z:
            for name, text in FAKE.items():
                z.writestr(name, text)
        patch = mock.patch.object(socc, "wheel", lambda work, w: whl)
        patch.start()
        self.addCleanup(patch.stop)

    def online(self, **boards) -> dict:
        names = []
        for name, text in {**{f"b{i:02}": "ok" for i in range(20)}, **boards}.items():
            p = self.kernel / soccmore.DTS / "rockchip" / f"{name}.dts"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
            names.append(str(p.relative_to(self.kernel)))
        raw = webcheck.pack({"include/x.h": b""})
        sha = __import__("hashlib").sha256(raw).hexdigest()
        socc._write(self.work / "check" / webcheck._pack_name("rockchip", sha), raw)
        return {"tag": "v1.0", "socc": "9.9", "wheel": {"sha256": "x"}, "packs": {"rockchip": sha}, "boards": dict.fromkeys(names)}

    def test_a_board_that_crashes_or_raises_is_left_out(self):
        online = self.online(crash="crash", bad="raise")
        with mock.patch.object(soccmore, "warn") as warn:
            self.assertTrue(soccmore.update(self.root, self.work, lambda tag: self.kernel, online))
        got = soccmore.load(self.root)
        self.assertEqual(len(got["boards"]), 20)
        self.assertTrue(got["examples"])
        self.assertIn("crash", warn.call_args.args[0])
        (f,) = got["boards"][soccmore.DTS + "rockchip/b00.dts"]["conflicts"]
        self.assertEqual((f["key"], f["severity"]), ("IRQ-C01 /a /b", "error"))
        # nothing changed: not run again, and the packs are there
        self.assertFalse(soccmore.update(self.root, self.work, mock.Mock(side_effect=AssertionError), online))

    def test_failing_on_many_boards_keeps_the_last_results(self):
        with self.assertRaisesRegex(RuntimeError, "ValueError: no"):
            soccmore.update(self.root, self.work, lambda tag: self.kernel, self.online(**{f"b{i:02}": "raise" for i in range(5)}))
        self.assertIsNone(soccmore.load(self.root))

    def test_unreadable_results_are_none(self):
        (self.root / "cache/socc").mkdir(parents=True)
        for raw in (b"x", gzip.compress(b"{}"), gzip.compress(b"[]"), gzip.compress(b'{"boards": {"a": {}}}')):
            (self.root / "cache/socc/more.json.gz").write_bytes(raw)
            with mock.patch.object(soccmore, "warn"):
                self.assertIsNone(soccmore.load(self.root))


class Judge(unittest.TestCase):
    def test_a_flood_of_new_conflicts_is_not_shown(self):
        last = results({str(i): ("s", []) for i in range(20)})
        few = results({str(i): ("s", [CLASH] if i < 2 else []) for i in range(20)})
        many = results({str(i): ("s", [CLASH] if i < 3 else []) for i in range(20)})
        self.assertEqual(soccmore.judge(last, few), [])
        self.assertEqual(soccmore.judge(last, many), [CLASH["key"]])
        self.assertEqual(soccmore.judge(None, many), [])
        self.assertEqual(soccmore.judge({**last, "known": [CLASH["key"]]}, many), [])
        self.assertEqual(soccmore.source_errors({**many, "held": [CLASH["key"]]}, "0"), [])

    def test_what_depends_on_the_board_is_left_out(self):
        def f(kind, *paths, severity="error"):
            return {**CLASH, "kind": kind, "severity": severity, "nodes": [[p, "", 0] for p in paths]}
        kept = [f("interrupt", A, B), f("memory", "/soc/a@1", "/soc/b@2"), f("interrupt", "/soc/i2c@1/rtc@51", A)]
        left = [f("interrupt", "/soc/i2c@1/rtc@51", "/soc/i2c@2/pmic@20"), f("memory", "/memory@0", "/soc/a@1"),
                f("memory", "/reserved-memory/x@1", "/reserved-memory/y@1"), f("memory", A, severity="warning")]
        self.assertEqual(soccmore.source_errors(results({"b": ("s", left + kept)}), "b"), kept)
        for data in (None, results({"b": ("s", None)})):
            self.assertEqual(soccmore.source_errors(data, "b"), [])


class Words(unittest.TestCase):
    def setUp(self):
        self.site = Site.__new__(Site)
        self.site.chk = None
        self.site.d = {"socs": {}, "boards": []}
        self.site.socc = {"tag": "v9.9", "socc": "1.2.3", "boards": {b: {"soc": "s", "findings": []} for b in "ab"} | {"c": {"why": "soc"}}}
        self.site.more = results({"a": ("s", [CLASH]), "b": ("s", [CLASH]), "c": ("s", [])})

    def test_a_conflict_is_the_kernels_and_escaped(self):
        a = {"dts": "a", "soc": "s"}
        self.assertIn("1 problem in the kernel source", self.site.socc_line("en", a))
        for lang in ("en", "zh"):
            card = self.site.socc_card(lang, a)
            self.assertIn("&lt;b&gt;", card)
            self.assertIn(A, card)
            self.assertIn(render.e(T[lang]["sc_same"].format(n=2, of=3, soc="S")), card)
        self.assertTrue(self.site.socc_line("en", {"dts": "c", "soc": "s"}).startswith("Not checked"))

    def test_the_filter_on_the_home_page(self):
        self.assertEqual([self.site.source_state({"dts": b}) for b in "abc"], ["bad", "bad", "no"])
        self.site.more = None
        self.assertEqual(self.site.source_state({"dts": "a"}), "ok")
        self.site.socc = None
        self.assertEqual(self.site.source_state({"dts": "a"}), "no")

    def test_pads(self):
        self.site.more["boards"]["a"]["pads"] = [["GPIO0_A1", "<i>", "input", "up", "level 2", "/soc/i2c@1/rtc@51; /serial@2"]]
        for lang, pull in (("en", ">up<"), ("zh", ">上拉<")):
            card, n = self.site.pads_card(lang, {"dts": "a"})
            self.assertEqual(n, 1)
            for text in ("&lt;i&gt;", pull, "i2c@1/<wbr>rtc@51, serial@2", 'data-filter-rows="pads-table"'):
                self.assertIn(text, card)
        self.assertEqual(self.site.pads_card("en", {"dts": "b"}), ("", 0))

    def test_both_languages_say_the_same_things(self):
        en, zh = T["en"]["chk_js"], T["zh"]["chk_js"]
        self.assertEqual(en.keys(), zh.keys())
        for k in en:
            self.assertEqual(type(en[k]), type(zh[k]), k)
            if isinstance(en[k], dict):
                self.assertEqual(en[k].keys(), zh[k].keys(), k)
            elif isinstance(en[k], list):
                self.assertEqual(len(en[k]), len(zh[k]), k)
            else:
                self.assertEqual(sorted(render.re.findall(r"\{\w+\}", en[k])), sorted(render.re.findall(r"\{\w+\}", zh[k])), k)


class Publish(unittest.TestCase):
    def test_a_board_is_found_by_its_first_compatible(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            dts = soccmore.DTS + "acme/a.dts"
            (work / "k" / dts).parent.mkdir(parents=True)
            (work / "k" / dts).write_text("x")
            data = results({dts: ("s", [CLASH])}, packs=soccmore.make_packs(work, work / "k", [dts]))
            board = {"id": "a", "model": None, "dts": dts, "compatible": ["acme,a", "acme,s"],
                     "peripherals": [{"path": "/i2c@1/x@1", "compatible": "c", "enabled": True, "driver_since": "v1"}]}
            (work / "out").mkdir()
            found = {"boards": {dts: {"soc": "s", "findings": [{"code": "X-1", "location": "/y"}]}}}
            index = soccmore.publish(work, data, found, [board], work / "out")
            self.assertEqual(index["known"], {"acme,a": [CLASH["key"], "X-1 /y"]})
            self.assertEqual(index["more"]["conflicts"], {CLASH["key"]: {"s": 1}})
            pack = index["more"]["packs"]["acme"]
            self.assertEqual(pack["boards"], ["acme,a"])
            self.assertEqual(zipfile.ZipFile(work / "out" / pack["file"]).namelist(), [dts])
            info = json.loads((work / "out" / pack["info"]).read_text())
            self.assertEqual(info["acme,a"][0]["peripherals"], [{"path": "/i2c@1/x@1", "compatible": "c", "enabled": True}])
            # no results: the page has what the board pages know, and no more
            self.assertNotIn("more", soccmore.publish(work, None, found, [board], work / "out"))
            # a pack that is nowhere: no comparison for that maker
            (work / "check").rename(work / "gone")
            with mock.patch.object(socc, "fetch", side_effect=OSError):
                self.assertEqual(soccmore.publish(work, data, found, [board], work / "out")["more"]["packs"], {})


class Parts(unittest.TestCase):
    """web/check/check.py and more.py with a socc that has none of the parts."""

    def setUp(self):
        class SourceError(ValueError):
            pass
        self.error = SourceError
        self.said = {}

        def check_source(raw, name, include=None, skip_missing=False):
            self.said = {"skip_missing": skip_missing}
            return {"findings": [{"code": "SE-002"}, {"code": "A-1", "file": name, "line": 2}], "missing_labels": ["de"]}
        api = types.SimpleNamespace(SourceError=SourceError, check_source=check_source, TESTED_SOCS={"rk3588"})
        patch = mock.patch.dict(sys.modules, {"socc": types.ModuleType("socc"), "socc.api": api})
        patch.start()
        self.addCleanup(patch.stop)
        self.check = self.load("site_check", "check.py")
        self.more = self.load("site_more", "more.py")

    def load(self, name: str, file: str):
        spec = importlib.util.spec_from_file_location(name, webcheck.WEB / file)
        sys.modules[name] = module = importlib.util.module_from_spec(spec)
        with mock.patch.object(sys, "dont_write_bytecode", True):
            spec.loader.exec_module(module)
        return module

    def test_a_socc_without_a_part_has_no_result_of_it(self):
        model = types.SimpleNamespace(name="rk3588", is_built_on=lambda v: True)
        self.assertIsNone(self.more.conflicts(model))
        self.assertIsNone(self.more.pads(model))
        self.assertIsNone(self.more.differences(model, model))
        self.assertIsNone(self.more.chips({}, model))
        self.assertIsNone(self.more.conflicts(types.SimpleNamespace(name="other")))

    def test_a_vendor_kernels_tree_is_compared_by_its_chips_only(self):
        self.more.add_boards("acme", webcheck.pack({"a.dts": b"mainline"}), json.dumps({"acme,a": [{"id": "a", "model": "A", "dts": "a.dts"}]}))
        self.more._model.update(model=None, name="x.dts", symbols=False)
        self.more.read = lambda *a: ("theirs", "", [])
        self.more.differences = lambda theirs, model: {"total": 1, "entries": [], "all": [["changed", "/i2c@1/a@1", "reg", "", ""]]}
        self.more.chips = lambda board, model: [["other", "/i2c@1/a@1", "x", "y"], ["extra", "/i2c@2/b@2", "", "z"]]
        got = json.loads(self.more.part("mainline", "acme,a", "acme", False))
        self.assertEqual((got["tree"]["total"], [c[1] for c in got["chips"]]), (1, ["/i2c@1/a@1"]))
        got = json.loads(self.more.part("mainline", "acme,a", "acme", True))
        self.assertEqual((got["tree"], got["vendor"], len(got["chips"])), (None, True, 2))

    def test_socc_may_name_other_socs_for_conflicts(self):
        model = types.SimpleNamespace(name="rk3588")
        sys.modules["socc.api"].ANALYZE_TESTED_SOCS = {"other"}
        with mock.patch.dict(sys.modules, {"socc.memmap": types.SimpleNamespace(check_memory=None)}):
            self.assertIsNone(self.more.conflicts(model))
        self.assertEqual(self.more.api_socs(), {"other"})

    def test_socc_goes_on_without_what_is_missing_if_it_can(self):
        got = json.loads(self.check.check("b.dts", b"a\n&x {\n y;\n};\nz", [], ""))["result"]
        self.assertTrue(self.said["skip_missing"])
        self.assertEqual(got["missing"], {"labels": ["de"], "includes": [], "macros": []})
        self.assertEqual([f["code"] for f in got["findings"]], ["A-1"])
        self.assertEqual(got["findings"][0]["context"], [[1, "a"], [2, "&x {"], [3, " y;"], [4, "};"]])

    def test_what_a_refused_file_lacks(self):
        said = lambda text: self.check.refused(self.error(text))["missing"]  # noqa: E731
        self.assertEqual(said("a.dts:1: x/y.h: no such file")["includes"], ["x/y.h"])
        self.assertEqual(said("Label or path &de not found (a.dts:3)")["labels"], ["de"])
        self.assertIsNone(said("a.dts: there is no device tree in this file"))

    def test_the_readers_file_goes_before_the_kernels(self):
        self.check.add_pack(webcheck.pack({"arch/arm64/boot/dts/acme/s.dtsi": b"theirs", "include/dt-bindings/x.h": b"x"}))
        include = self.check.finder({"s.dtsi": "own"}, "acme")
        self.assertEqual(include("s.dtsi", "b.dts", '"'), ("s.dtsi", "own"))
        self.assertEqual(self.check.finder({}, "acme")("s.dtsi", "b.dts", '"')[1], "theirs")
        self.assertEqual(include("dt-bindings/x.h", "b.dts", "<"), ("include/dt-bindings/x.h", "x"))
        self.assertIsNone(include("../../../../../../etc/passwd", "b.dts", '"'))

    def test_values_are_written_as_a_source_has_them(self):
        for prop, value, text in (("reg", [0, 0xfe2c0000], "<0x0 0xfe2c0000>"), ("status", "okay", '"okay"'), ("cd-gpios", ["&gpio0", 4, 1], "<&gpio0 4 1>"),
                                  ("regulator-min-microvolt", 3300000, "<3300000>"), ("disable-wp", True, "")):
            self.assertEqual(self.more.shown(prop, value), text)


if __name__ == "__main__":
    unittest.main()
