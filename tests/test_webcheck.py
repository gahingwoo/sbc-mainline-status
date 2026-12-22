import base64
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sbcml import socc, webcheck
from sbcml.render import content_policy


def tree(files: dict[str, str]) -> Path:
    root = Path(tempfile.mkdtemp())
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    (root / "scripts/dtc/include-prefixes").mkdir(parents=True)
    for link, to in (("arm64", "arch/arm64/boot/dts"), ("arm", "arch/arm/boot/dts"), ("dt-bindings", "include/dt-bindings")):
        (root / "scripts/dtc/include-prefixes" / link).symlink_to(f"../../../{to}")
    return root


class Includes(unittest.TestCase):
    def test_everything_a_vendors_trees_include(self):
        k = tree({
            "arch/arm64/boot/dts/acme/a.dts": '#include "soc.dtsi"\n#include <arm/shared.dtsi>\n#include <dt-bindings/clock/acme.h>\n',
            "arch/arm64/boot/dts/acme/soc.dtsi": '#include <dt-bindings/input/input.h>\n/include/ "old.dtsi"\n#include "gone.dtsi"\n',
            "arch/arm64/boot/dts/acme/old.dtsi": "", "arch/arm64/boot/dts/acme/unused.dtsi": "",
            "arch/arm64/boot/dts/other/o.dtsi": "", "arch/arm/boot/dts/shared.dtsi": "",
            "include/dt-bindings/clock/acme.h": "", "include/dt-bindings/clock/other.h": "",
            "include/dt-bindings/gpio/gpio.h": "", "include/uapi/linux/input-event-codes.h": "#define KEY_A 30\n",
            "include/dt-bindings/input/input.h": '#include "linux-event-codes.h"\n',
        })
        (k / "include/dt-bindings/input/linux-event-codes.h").symlink_to("../../uapi/linux/input-event-codes.h")
        got = webcheck.includes(k, "acme")
        self.assertEqual(sorted(got), [
            "arch/arm/boot/dts/shared.dtsi", "arch/arm64/boot/dts/acme/old.dtsi", "arch/arm64/boot/dts/acme/soc.dtsi",
            "arch/arm64/boot/dts/acme/unused.dtsi", "include/dt-bindings/clock/acme.h", "include/dt-bindings/gpio/gpio.h",
            "include/dt-bindings/input/input.h", "include/dt-bindings/input/linux-event-codes.h"])
        # a header that is a link keeps the name it is included by
        self.assertIn(b"KEY_A", got["include/dt-bindings/input/linux-event-codes.h"])
        self.assertEqual(webcheck.pack(got), webcheck.pack(dict(reversed(got.items()))))


class Summary(unittest.TestCase):
    def test_counts_boards_not_findings(self):
        f = {"code": "A-1", "location": "/x"}
        r = {"soc": "s", "findings": [f, f]}
        got = webcheck.summarise({"a": r, "b": r, "c": {"soc": "s", "findings": [{**f, "location": "/y"}]}, "d": {"why": "soc"}})
        self.assertEqual(got, {"s": {"boards": 3, "findings": {"A-1 /x": 2}}})


class Page(unittest.TestCase):
    def test_policy_names_each_inline_script(self):
        page = content_policy('<meta charset="utf-8">\n<script>a()</script><script src="x.js"></script>')
        want = base64.b64encode(hashlib.sha256(b"a()").digest()).decode()
        self.assertEqual(page.count("sha256-"), 1)
        self.assertIn(f"'sha256-{want}'", page)
        self.assertIn("connect-src 'self';", page)
        self.assertLess(page.index("Content-Security-Policy"), page.index("<script>"))


class Sources(unittest.TestCase):
    """Where the page's files come from when a server is gone."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.work = self.root / "work"
        self.kernel = tree({"arch/arm64/boot/dts/acme/soc.dtsi": "x", "arch/arm64/boot/dts/acme/a.dts": '#include "soc.dtsi"\n'})
        raw = webcheck.pack(webcheck.includes(self.kernel, "acme"))
        self.sha = hashlib.sha256(raw).hexdigest()
        one = hashlib.sha256(b"1").hexdigest()
        self.data = {"tag": "v1.0", "socc": "1.0", "wheel": {"version": "1.0", "sha256": one, "url": "https://pypi/w"},
                     "packs": {"acme": self.sha}, "boards": {"arch/arm64/boot/dts/acme/a.dts": {"why": "soc"}}}
        self.web = {"https://pypi/w": b"1", f"https://cdn.jsdelivr.net/pyodide/v{webcheck.PYODIDE}/full/p.mjs": b"1",
                    socc.published(f"acme-{self.sha[:10]}.zip"): raw}
        for target, name, value in ((webcheck, "PYODIDE_FILES", {"p.mjs": one}), (socc, "urlopen", self.urlopen)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def urlopen(self, url):
        if url not in self.web:
            raise OSError("gone")
        return io.BytesIO(self.web[url])

    def load(self) -> bool:
        with mock.patch.object(webcheck, "warn"):
            return webcheck.load(self.root, self.work, self.data)

    def test_the_makers_servers(self):
        self.assertTrue(self.load())
        self.web.clear()
        self.assertTrue(self.load())  # here already

    def test_the_published_site_when_they_are_gone_or_wrong(self):
        self.web = {socc.published(f"pyodide-{webcheck.PYODIDE}/p.mjs"): b"1", socc.published("soc_consistency-1.0-py3-none-any.whl"): b"1",
                    "https://pypi/w": b"other", **{u: r for u, r in self.web.items() if u.endswith(".zip")}}
        self.assertTrue(self.load())

    def test_include_files_are_made_again(self):
        self.web = {u: r for u, r in self.web.items() if not u.endswith(".zip")}
        self.assertFalse(self.load())  # render has no kernel
        self.data["packs"] = {"acme": "0" * 64}  # another zlib made the last ones
        socc.save(self.root, self.data)
        webcheck.prepare(self.root, self.work, self.data, lambda tag: self.kernel)
        self.data = socc.load(self.root)
        self.assertEqual(self.data["packs"], {"acme": self.sha})
        self.assertTrue(self.load())
        index = json.loads((self.root / "out" / self.publish()).read_text())
        self.assertEqual(index["packs"]["acme"]["names"], ["soc.dtsi"])

    def publish(self) -> str:
        return webcheck.publish(self.work, self.data, [], self.root / "out")

    def test_compiled_files(self):
        raw = b"compiled"
        self.data["fast"] = {"python": hashlib.sha256(raw).hexdigest(), "socc": "0" * 64}
        name = webcheck._fast_names(self.data)["python"][0]
        self.web[socc.published(name)] = raw
        self.assertTrue(self.load())
        index = json.loads((self.root / "out" / self.publish()).read_text())
        # the one that is gone is replaced by what it was made from
        self.assertEqual((index["python"], index["wheel"]), (name, "soc_consistency-1.0-py3-none-any.whl"))
        # with a kernel at hand, in the update, they are made again
        with mock.patch.object(webcheck, "make_fast", return_value={"python": "1", "socc": "2"}):
            webcheck.prepare(self.root, self.work, self.data, lambda tag: self.kernel)
        self.assertEqual(socc.load(self.root)["fast"], {"python": "1", "socc": "2"})

    def test_no_page_without_them(self):
        self.web.clear()
        self.assertFalse(self.load())
        del self.data["packs"]
        self.assertFalse(self.load())


class Trial(unittest.TestCase):
    """What the worker's answer under node leads to; node itself is not run
    here, since a test that fails stops the site."""

    def trial(self, answer, cli=None, fast=None):
        f = {"code": "A-1", "severity": "error", "message": "m", "location": "/x", "line": 3}
        out = mock.Mock(stdout=answer([{"type": "result", "result": {"tested": True, "findings": fs}} for fs in ([f], [])]), stderr="trace")
        with tempfile.TemporaryDirectory() as td, mock.patch.object(webcheck, "publish", return_value="i.json"), \
                mock.patch.object(webcheck, "make_fast", **(fast or {"return_value": {"python": "p"}})), mock.patch.object(webcheck, "warn") as self.warn, \
                mock.patch.object(webcheck, "make_packs", return_value={"v": "s"}), \
                mock.patch.object(webcheck, "run", lambda k, b, w: {b[0]: {"findings": [f] if cli is None else cli}}), \
                mock.patch.object(webcheck.subprocess, "run", return_value=out):
            self.new = {"boards": {"a.dts": {"soc": "s", "findings": []}, "b.dts": {"why": "soc"}}}
            return webcheck.trial(Path(td), Path("w"), Path("k"), self.new)

    def test_answers(self):
        self.assertEqual(self.trial(lambda a: "noise\n" + json.dumps(a) + "\n"), {"v": "s"})
        self.assertEqual(self.new["fast"], {"python": "p"})
        self.warn.assert_not_called()
        for why, answer in (("does not run", lambda a: ""), ("does not run", lambda a: "null"),
                            ("no memory", lambda a: json.dumps([{"type": "failed", "message": "no memory"}])),
                            ("something else in a.dts", lambda a: json.dumps([a[0], a[0]])),
                            ("something else in conflict.dts", lambda a: json.dumps([{"type": "refused"}, a[1]]))):
            with self.assertRaisesRegex(socc.Refused, why):
                self.trial(answer)
        with self.assertRaisesRegex(socc.Refused, "two devices on one pad"):
            self.trial(json.dumps, cli=[])

    def test_without_compiled_files_the_page_goes_online_all_the_same(self):
        ok = lambda a: json.dumps(a)  # noqa: E731
        self.trial(ok, fast={"side_effect": webcheck.subprocess.CalledProcessError(1, "node", stderr="broken")})
        self.assertEqual(self.new["fast"], {})
        self.assertIn("broken", self.warn.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
