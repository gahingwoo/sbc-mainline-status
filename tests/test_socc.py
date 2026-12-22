import gzip
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from sbcml import socc, webcheck
from sbcml.cli import main
from sbcml.render import Site

ERROR = {"code": "A-1", "severity": "error", "message": "<b>", "location": "/x"}

# A socc whose behaviour a board's own file and MODE decide.
FAKE = '''
import json, os, sys, time
MODE = %r
if MODE == "broken": raise ImportError("no module named new_thing")
class check:
    @staticmethod
    def main(args, standalone_mode):
        text = open(args[0]).read()
        if "crash" in text: os._exit(3)
        if "hang" in text: time.sleep(60)
        if "raise" in text: raise ValueError("no")
        if "rule" in text: print("Warning: rule A-1 raised an exception: x", file=sys.stderr)
        print("Loaded device tree (SoC: %%s)" %% text.split()[0], file=sys.stderr)
        n = 1 + ("mistake" in text) + (MODE == "flood")
        print(json.dumps({"violations": [dict(code="A-1", severity="error", message="m", location="/%%d" %% i, line=1) for i in range(n)]}))
        raise SystemExit(3)
'''


def fake(mode: str = "", version: str = "") -> bytes:
    """version only tells two wheels apart."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        put = lambda name, text: z.writestr(zipfile.ZipInfo(name), text)  # noqa: E731 - no time of day in it
        put("socc/__init__.py", f"# {version}\n")
        put("socc/api.py", "TESTED_SOCS = {'%s'}\n" % ("other" if mode == "narrow" else "rk3588"))
        put("socc/commands/__init__.py", "")
        put("socc/commands/core.py", FAKE % mode)
    return buf.getvalue()


class Keeping(unittest.TestCase):
    """What a run does with a new socc or kernel release. PyPI, the check
    page's trial and the kernel are made here; nothing is fetched."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        (self.root / "k").mkdir()
        self.pypi, self.files, self.down, self.trees = [], {}, False, 0
        self.trial = mock.Mock(return_value={})
        self.warn = mock.Mock()
        for target, name, value in ((socc, "urlopen", self.urlopen), (webcheck, "trial", self.trial), (socc, "warn", self.warn),
                                    (socc, "TIMEOUT", 10)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.boards = [f"b{i}.dts" for i in range(20)]
        for b in self.boards:
            self.tree(b, "rk3588")

    def urlopen(self, req, timeout=0):
        url = getattr(req, "full_url", req)
        if self.down or (url != socc.INDEX and url not in self.files):
            raise OSError("no route")
        if url == socc.INDEX:
            return io.BytesIO(self.pypi if isinstance(self.pypi, bytes) else json.dumps({"files": self.pypi}).encode())
        return io.BytesIO(self.files[url])

    def release(self, version: str, mode: str = "", **more) -> None:
        raw, name = fake(mode, version), f"soc_consistency-{version}-py3-none-any.whl"
        url = f"https://files.pythonhosted.org/{name}"
        self.files[url] = raw
        self.pypi.append({"filename": name, "url": url, "hashes": {"sha256": hashlib.sha256(raw).hexdigest()}, "yanked": False,
                          "requires-python": ">=3.8", **more})

    def tree(self, board: str, text: str) -> None:
        (self.root / "k" / board).write_text(text + "\n")

    def run_at(self, tag: str) -> tuple:
        """One run; what is online after it, and how often a kernel was needed."""
        self.trees = 0
        self.warn.reset_mock()

        def checkout(_):
            self.trees += 1
            return self.root / "k"
        socc.update(self.root, self.root / "work", checkout, tag, self.boards)
        d = socc.load(self.root)
        return (d["socc"], d["tag"]) if d else None

    def warned(self) -> str:
        return " ".join(c.args[0] for c in self.warn.call_args_list)

    def start(self, tag: str = "v1.0") -> None:
        self.release("1.0")
        self.assertEqual(self.run_at(tag), ("1.0", tag))

    def test_a_new_socc_goes_online(self):
        self.start()
        self.assertEqual((self.run_at("v1.0"), self.trees), (("1.0", "v1.0"), 0))  # nothing new: nothing done
        self.release("1.10")
        self.release("1.9")
        self.assertEqual(self.run_at("v1.0"), ("1.10", "v1.0"))
        self.assertEqual(self.warned(), "")
        self.assertEqual(json.loads((self.root / "cache/socc/version.json").read_text())["version"], "1.10")

    def test_a_worse_socc_does_not_and_is_tried_once(self):
        for mode, why in (("broken", "no module named new_thing"), ("narrow", "checked no board"), ("flood", "20 of 20 boards")):
            with self.subTest(mode):
                self.setUp()
                self.start()
                self.release("2.0", mode)
                self.assertEqual(self.run_at("v1.0"), ("1.0", "v1.0"))
                self.assertIn(why, self.warned())
                self.assertEqual((self.run_at("v1.0"), self.trees), (("1.0", "v1.0"), 0))
                self.assertIn(why, self.warned())  # still said, not tried
                # the release after: both are tried, the good one goes online
                self.assertEqual((self.run_at("v1.1"), self.trees), (("1.0", "v1.1"), 2))
                self.release("2.1")
                self.assertEqual(self.run_at("v1.1"), ("2.1", "v1.1"))

    def test_the_check_page_has_its_say(self):
        self.start()
        self.release("2.0")
        self.trial.side_effect = socc.Refused("not in a browser")
        self.assertEqual(self.run_at("v1.0"), ("1.0", "v1.0"))
        self.assertEqual((self.run_at("v1.0"), self.trees), (("1.0", "v1.0"), 0))
        self.setUp()
        self.start()
        self.release("2.0")
        self.trial.side_effect = FileNotFoundError("node")  # not socc's fault: tried again
        self.assertEqual(self.run_at("v1.0"), ("1.0", "v1.0"))
        self.trial.side_effect = None
        self.assertEqual(self.run_at("v1.0"), ("2.0", "v1.0"))

    def test_pypi_down_or_strange(self):
        self.start()
        good = self.pypi
        for answer in (b"<html>", b"[]", b'{"files": [{}]}', b'{"files": []}'):
            self.pypi = answer
            self.assertEqual((self.run_at("v1.0"), self.trees), (("1.0", "v1.0"), 0))
            self.assertIn("PyPI was not read", self.warned())
        self.pypi, self.down = good, True
        self.assertEqual(self.run_at("v1.1"), ("1.0", "v1.1"))  # a new kernel release needs no PyPI

    def test_only_final_releases_for_these_pythons(self):
        self.start()
        self.release("1.1", yanked="broken")
        self.release("1.2", **{"requires-python": ">=3.99"})
        self.release("2.0rc1")
        self.release("2.1", url="https://example.com/soc_consistency-2.1-py3-none-any.whl")
        self.assertEqual((self.run_at("v1.0"), self.trees), (("1.0", "v1.0"), 0))
        self.pypi[0]["yanked"] = True  # the one in use: back to the one before
        self.release("0.9")
        self.assertEqual(self.run_at("v1.0"), ("0.9", "v1.0"))

    def test_another_file_than_pypi_says(self):
        self.start()
        self.release("2.0")
        url = self.pypi[1]["url"]
        good, self.files[url] = self.files[url], b"x"
        self.assertEqual(self.run_at("v1.0"), ("1.0", "v1.0"))
        self.assertIn("not the file it should be", self.warned())
        self.files[url] = good
        self.assertEqual(self.run_at("v1.0"), ("2.0", "v1.0"))

    def test_a_new_kernel_release(self):
        self.start()
        self.tree("b0.dts", "rk3588 mistake")
        self.boards = self.boards[:-1] + ["new.dts"]
        self.tree("new.dts", "rk3588 mistake")
        self.assertEqual(self.run_at("v1.1"), ("1.0", "v1.1"))
        d = socc.load(self.root)
        self.assertEqual(sorted(d["boards"]), sorted(self.boards))  # a board that is gone leaves nothing
        self.assertEqual((len(socc.errors(d, "b0.dts")), len(d["boards"]["b0.dts"]["findings"])), (1, 2))

    def test_a_flood_with_a_new_kernel_release(self):
        self.start()
        for b in self.boards[:5]:
            self.tree(b, "rk3588 mistake")
        self.assertEqual(self.run_at("v1.1"), ("1.0", "v1.0"))
        self.assertIn("5 of 20 boards", self.warned())
        self.assertIn("Online stays socc 1.0 at v1.0", self.warned())
        self.assertEqual((self.run_at("v1.1"), self.trees), (("1.0", "v1.0"), 0))
        # another release alone, or another socc alone, does not settle it
        self.assertEqual(self.run_at("v1.2"), ("1.0", "v1.0"))
        self.release("1.1")
        self.assertEqual(self.run_at("v1.1"), ("1.0", "v1.0"))
        # a later socc still says so of a later release: it is true
        self.assertEqual(self.run_at("v1.2"), ("1.1", "v1.2"))

    def test_lost_files(self):
        self.start()
        cache = self.root / "cache/socc"
        (cache / "results.json.gz").unlink()
        self.assertEqual(self.run_at("v1.0"), ("1.0", "v1.0"))
        (cache / "version.json").write_text("{")
        self.assertEqual((self.run_at("v1.0"), self.trees), (("1.0", "v1.0"), 0))
        for f in cache.iterdir():
            f.unlink()
        self.down = True
        self.assertIsNone(self.run_at("v1.0"))
        self.down = False
        self.assertEqual(self.run_at("v1.0"), ("1.0", "v1.0"))

    def test_held_by_hand(self):
        self.start()
        self.release("2.0")
        self.run_at("v1.0")
        old = self.pypi[0]
        path = self.root / "cache/socc/version.json"
        path.write_text(json.dumps({"hold": True, "version": "1.0", "sha256": old["hashes"]["sha256"], "url": old["url"]}))
        self.assertEqual(self.run_at("v1.0"), ("1.0", "v1.0"))
        self.release("3.0")
        self.assertEqual((self.run_at("v1.0"), self.trees), (("1.0", "v1.0"), 0))
        self.assertTrue(json.loads(path.read_text())["hold"])

    def test_a_board_that_fails_does_not_stop_the_others(self):
        self.boards = ["good.dts", "crash.dts", "hang.dts", "raise.dts", "rule.dts", "cpp.dts", "other.dts", "last.dts"]
        for b, text in zip(self.boards, ("rk3588", "crash", "hang", "raise", "rk3588 rule", "#error no", "unknown", "rk3588")):
            self.tree(b, text)
        self.start()
        state = {b.removesuffix(".dts"): r.get("why") or len(r["findings"]) for b, r in socc.load(self.root)["boards"].items()}
        self.assertEqual(state, {"good": 1, "last": 1, "other": "soc", "crash": "failed", "hang": "failed", "raise": "failed",
                                 "rule": "failed", "cpp": "failed"})
        for name in ("crash", "hang", "raise", "rule"):
            self.assertIn(name, self.warned())

    def test_the_command_never_fails(self):
        with mock.patch.object(socc, "update", side_effect=OSError("offline")), mock.patch.object(socc, "load", return_value=None), \
                mock.patch("sbcml.cli.warn") as warn:
            self.assertEqual(main(["socc"]), 0)
        self.assertIn("offline", warn.call_args.args[0])

    def test_unreadable_results_are_none(self):
        (self.root / "cache/socc").mkdir(parents=True)
        for raw in (b"x", gzip.compress(b"{}"), gzip.compress(b"[]"), gzip.compress(b"{"),
                    gzip.compress(b'{"tag": "v1", "socc": "1", "boards": {"a": {"soc": "s", "findings": [{}]}}}')):
            (self.root / "cache/socc/results.json.gz").write_bytes(raw)
            self.assertIsNone(socc.load(self.root))


class Words(unittest.TestCase):
    """What a board page says, for each outcome."""

    def setUp(self):
        self.site = Site.__new__(Site)
        self.site.chk = False
        self.site.more = None
        self.site.socc = {"tag": "v9.9", "socc": "1.2.3", "boards": {
            "bad": {"soc": "s", "findings": [ERROR, ERROR, {**ERROR, "severity": "warning", "message": "w"}]},
            "none": {"soc": "s", "findings": [{**ERROR, "severity": "warning"}]}, "soc": {"why": "soc"}, "failed": {"why": "failed"}}}

    def test_each_outcome(self):
        line = {b: self.site.socc_line("en", {"dts": b}) for b in ("bad", "none", "soc", "failed", "new")}
        self.assertIn("1 problem in the kernel source", line["bad"])
        self.assertIn("not in your board", line["bad"])
        self.assertIn("whether the board works is another question", line["none"])
        for b, why in (("soc", "no data of this SoC"), ("failed", "did not finish"), ("new", "was before this board")):
            self.assertTrue(line[b].startswith("Not checked<"), line[b])
            self.assertIn(why, line[b])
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
