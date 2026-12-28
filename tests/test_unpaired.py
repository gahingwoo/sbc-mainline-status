"""Boards that Armbian has and mainline does not (build.unpaired_state, render)."""
import json
import re
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

from sbcml.build import _unlinked_why, unpaired_state
from sbcml.render import LANGS, Site

ROOT = Path(__file__).resolve().parent.parent
SUPPORT = {"rk3588": {"hdmi": {"soc_dt": "v6.13", "driver": "v6.15", "described": 9, "first_board": "v6.15"},
                      "npu": {"soc_dt": None, "driver": None, "described": 0, "first_board": None},
                      "rtc": {"soc_dt": None, "driver": None, "described": 9, "first_board": "v6.1"}}}


def rec(features, tree="rockchip/rk3588-x.dtb", chip="rockchip,rk3588", soc="rk3588", vendor=False, **more):
    v = {"kernel": "7.3.10", "vendor_kernel": vendor, **({"features": features, "dtb": "rk3588-x.dtb"} if features else {})}
    r = {"id": "x", "branches": {"edge": v}, "link": {"boot_fdt_file": tree, "why": {"kind": "own_tree", "tree": tree}}, **more}
    if chip:
        r["compatible"] = ["maker,x", chip]
    if soc:
        r["soc_family"] = r["soc"] = soc
    return r


def state(r, preview=None):
    unpaired_state([r], SUPPORT, preview, {"rk3588-rock-5b", "mt7981b-openwrt-one"})
    return r["mainline"]


class State(unittest.TestCase):
    def test_tree_only(self):
        m = state(rec({"hdmi": "described", "rtc": "partial", "npu": "disabled"}))
        self.assertEqual((m["state"], m["on"], m["lack"]), ("ready", ["hdmi", "rtc"], []))
        self.assertEqual(m["ready"], {"hdmi": "v6.15", "rtc": "v6.1"})  # the later of node and driver

    def test_a_feature_too(self):
        m = state(rec({"hdmi": "described", "npu": "described"}))
        self.assertEqual((m["state"], m["lack"]), ("partly", ["npu"]))

    def test_nearest_kernel_to_mainline(self):
        r = rec({"hdmi": "described", "npu": "described"}, vendor=True)
        self.assertEqual(state(r)["state"], "vendor")
        r["branches"]["current"] = {"kernel": "6.18.70", "vendor_kernel": False, "features": {"hdmi": "described"}}
        r["branches"]["bleedingedge"] = {"kernel": "7.4.1", "vendor_kernel": False, "features": {"hdmi": "described"}}
        m = state(r)
        self.assertEqual((m["state"], m["branch"]), ("ready", "bleedingedge"))

    def test_nothing_to_judge(self):
        self.assertEqual(state(rec(None, chip=None, soc=None))["state"], "nodata")
        r = rec(None, tree="allwinner/sun60i-a733-cubie-a7z.dtb", chip="arm,sun60iw2p1", soc=None)
        self.assertEqual((state(r)["state"], r["chip"]), ("nosoc", "a733"))

    def test_a_vendors_name_for_a_soc_mainline_has(self):
        r = rec(None, tree="mediatek/mt7981b-glinet-gl-mt2500-v1.dtb", chip="mediatek,mt7981", soc=None)
        self.assertEqual((state(r)["state"], r["chip"]), ("generic", "mt7981b"))

    def test_in_next(self):
        m = state(rec({"hdmi": "described"}), {"tag": "next-20261221", "new_boards": [{"id": "rk3588-x"}]})
        self.assertEqual(m["next"], "next-20261221")

    def test_uboot_names_a_mainline_tree(self):
        why = _unlinked_why({"boot_fdt_file": None, "bootconfig_seen": "a_defconfig"}, {"a_defconfig": "rockchip/rk3328-roc-cc.dts"},
                            {"rockchip/rk3328-roc-cc.dts": []})
        self.assertEqual(why["kind"], "uboot_tree")


DATA = json.loads((ROOT / "data/boards.json").read_text())


# the run that first builds with this code still has the last run's data here
@unittest.skipUnless(all("mainline" in a for a in DATA["armbian_only"]), "data/boards.json is of an older build")
class Pages(unittest.TestCase):
    """The site's own data, rendered."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data = DATA
        cls.site = Site(cls.data, Path(cls.tmp.name) / "site", ROOT / "web")
        cls.site.out.mkdir()
        cls.site.search_ver = "x"
        cls.site.assets = defaultdict(str)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_board_page_has_the_three_buttons_and_its_feed(self):
        a = next(a for a in self.data["armbian_only"] if a["mainline"]["state"] == "ready")
        self.site.feeds()
        for lang in LANGS:
            self.site.armbian_board(lang, a)
            page = (self.site.out / self.site.page_path(lang, f"armbian/{a['id']}/") / "index.html").read_text()
            self.assertIn(f'data-compare-add="armbian-{a["id"]}"', page)
            self.assertIn("https://www.google.com/search?q=", page)
            feed = self.site.page_path(lang, "feed/") + f"armbian-{a['id']}.xml"
            self.assertIn(feed + '"', page)
            self.assertTrue((self.site.out / feed).exists())

    def test_compare_has_every_board_the_lists_offer(self):
        for lang in LANGS:
            self.site.armbian_list(lang)
            self.site.compare(lang)
            boards = self.site.compare_data(lang)["boards"]
            table = (self.site.out / self.site.page_path(lang, "armbian/") / "index.html").read_text()
            picker = (self.site.out / self.site.page_path(lang, "compare/") / "index.html").read_text()
            added = re.findall(r'data-compare-add="([^"]+)"', table)
            self.assertEqual(len(added), len(self.data["armbian_only"]))
            for i in added:
                self.assertIn(i, boards)
                self.assertIn(f'<option value="{i}">', picker)

    def test_paired_board_leads_to_its_new_page(self):
        b = next(b for b in self.data["boards"] if b["armbian"])
        aid = b["armbian"][0]["id"]
        self.site._paired = {aid: {"board": b, "date": "2026-12-28"}}
        try:
            self.site.armbian_moved("en")
            page = (self.site.out / "armbian" / aid / "index.html").read_text()
            self.assertIn(f"url=../../board/{b['id']}/", page)
            self.site.feeds()
            self.assertIn(b["id"], (self.site.out / f"feed/armbian-{aid}.xml").read_text())
            self.site.sitemap()
            self.assertNotIn(f"armbian/{aid}/", (self.site.out / "sitemap.xml").read_text())
        finally:
            del self.site._paired


if __name__ == "__main__":
    unittest.main()
