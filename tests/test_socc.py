import gzip
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from sbcml import socc
from sbcml.cli import main
from sbcml.render import Site

ERROR = {"code": "A-1", "severity": "error", "message": "<b>", "location": "/x"}

# A socc whose behaviour a board's own file decides.
FAKE = '''
import json, os, sys, time, types
class check:
    @staticmethod
    def main(args, standalone_mode):
        text = open(args[0]).read()
        if "crash" in text: os._exit(3)
        if "hang" in text: time.sleep(60)
        if "raise" in text: raise ValueError("no")
        if "rule" in text: print("Warning: rule A-1 raised an exception: x", file=sys.stderr)
        print("Loaded device tree (SoC: %s)" % text.split()[0], file=sys.stderr)
        print(json.dumps({"violations": [dict(code="A-1", severity="error", message="m", location="/x", line=1)]}))
        raise SystemExit(3)
'''


def fake_wheel() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("socc/__init__.py", "__version__ = '9.9'\n")
        z.writestr("socc/api.py", "TESTED_SOCS = {'rk3588'}\n")
        z.writestr("socc/commands/__init__.py", "")
        z.writestr("socc/commands/core.py", FAKE)
    return buf.getvalue()


WHEEL = fake_wheel()


def results(root: Path) -> dict:
    return json.loads(gzip.decompress((root / "cache/socc/results.json.gz").read_bytes()))


class Run(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        (self.root / "k").mkdir()

    def board(self, name: str, text: str, *compatible: str) -> dict:
        (self.root / "k" / f"{name}.dts").write_text(text + "\n")
        return {"dts": f"{name}.dts", "compatible": list(compatible)}

    def update(self, boards, **kw) -> bool:
        with mock.patch.object(socc, "wheel", lambda: ("w.whl", WHEEL)), mock.patch.object(socc, "TIMEOUT", 3):
            return socc.update(self.root, lambda: self.root / "k", "v1.0", boards, **kw)

    def test_a_board_that_fails_does_not_stop_the_others(self):
        rk = ("acme,x", "rockchip,rk3588")
        boards = [self.board("good", "rk3588", *rk), self.board("crash", "crash", *rk), self.board("hang", "hang", *rk),
                  self.board("raise", "raise", *rk), self.board("rule", "rk3588 rule", *rk), self.board("cpp", "#error no", *rk),
                  self.board("other", "unknown", "acme,y", "ti,am642"),
                  self.board("last", "rk3588", *rk)]
        with mock.patch.object(socc, "warn") as warn:
            self.assertTrue(self.update(boards))
        got = results(self.root)
        self.assertEqual((got["socc"], got["tag"]), ("9.9", "v1.0"))
        state = {b.removesuffix(".dts"): r.get("why") or len(r["findings"]) for b, r in got["boards"].items()}
        self.assertEqual(state, {"good": 1, "last": 1, "other": "soc", "crash": "failed", "hang": "failed",
                                 "raise": "failed", "rule": "failed", "cpp": "failed"})
        (call,) = warn.call_args_list
        for name in ("crash", "hang", "raise", "rule", "cpp"):
            self.assertIn(name, call.args[0])
        self.assertFalse(self.update(boards))  # nothing changed: not run again

    def test_no_board_at_all_keeps_the_last_results(self):
        rk = ("acme,x", "rockchip,rk3588")
        self.update([self.board("a", "rk3588", *rk)])
        before = results(self.root)
        with self.assertRaises(RuntimeError):
            self.update([self.board("a", "raise", *rk)], force=True)
        self.assertEqual(results(self.root), before)

    def test_the_command_never_fails(self):
        with mock.patch.object(socc, "update", side_effect=OSError("offline")), mock.patch("sbcml.cli.warn") as warn:
            self.assertEqual(main(["socc"]), 0)
        self.assertIn("offline", warn.call_args.args[0])

    def test_unreadable_results_are_none(self):
        self.assertIsNone(socc.load(self.root))
        (self.root / "cache/socc").mkdir(parents=True)
        for raw in (b"x", gzip.compress(b"{}"), gzip.compress(b"[]"), gzip.compress(b"{")):
            (self.root / "cache/socc/results.json.gz").write_bytes(raw)
            with mock.patch.object(socc, "warn"):
                self.assertIsNone(socc.load(self.root))

    def test_a_wheel_other_than_the_pinned_is_refused(self):
        env = {k: v for k, v in os.environ.items() if k != "SOCC_WHEEL"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch.object(socc, "urlopen", lambda *_: io.BytesIO(b"x")):
                self.assertRaisesRegex(ValueError, "differs", socc.wheel)


class Words(unittest.TestCase):
    """What a board page says, for each outcome."""

    def setUp(self):
        self.site = Site.__new__(Site)
        self.site.socc = {"tag": "v9.9", "socc": "1.2.3", "boards": {
            "bad": {"soc": "s", "findings": [ERROR, ERROR, {**ERROR, "severity": "warning", "message": "w"}]},
            "none": {"soc": "s", "findings": [{**ERROR, "severity": "warning"}]}, "soc": {"why": "soc"}, "failed": {"why": "failed"}}}

    def test_each_outcome(self):
        line = {b: self.site.socc_line("en", {"dts": b}) for b in ("bad", "none", "soc", "failed", "new")}
        self.assertIn("1 problem in the kernel source", line["bad"])
        self.assertIn("not in your board", line["bad"])
        self.assertIn("whether the board works is another question", line["none"])
        for b in ("soc", "failed", "new"):
            self.assertTrue(line[b].startswith("Not checked<"), line[b])
        for text in line.values():
            self.assertIn("1.2.3", text)

    def test_only_errors_are_listed(self):
        card = self.site.socc_card("en", {"dts": "bad"})
        self.assertEqual(card.count("<li"), 1)
        self.assertIn("&lt;b&gt;", card)
        self.assertIn("v9.9", card)
        self.assertEqual([self.site.socc_card(lang, {"dts": b}) for lang in ("en", "zh") for b in ("none", "soc", "new")], [""] * 6)
        self.site.socc = None
        self.assertEqual(self.site.socc_card("en", {"dts": "bad"}), "")


if __name__ == "__main__":
    unittest.main()
