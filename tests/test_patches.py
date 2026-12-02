import unittest

from sbcml.build import _board_patches
from sbcml.patches import norm_subject


class Patches(unittest.TestCase):
    def test_subject_prefixes_dropped(self):
        self.assertEqual(norm_subject("[PATCH v3 2/5] arm64: dts: rockchip: Add  X"), "arm64: dts: rockchip: add x")

    def test_same_patch_in_two_branches_is_one_row(self):
        st = {"where": "none"}
        rec = lambda br, k: {"subject": "arm64: dts: add hdmi", "dir": f"archive/x-{k}", "branches": [br], "kernel": k,
                             "status": st, "files": ["allwinner/h616.dtsi"]}
        idx = {"allwinner/h616.dtsi": [rec("current", "6.18"), rec("edge", "7.3")]}
        rows = _board_patches(idx, ["allwinner/zero3.dts", [["allwinner/h616.dtsi", []]]])
        self.assertEqual([r["branches"] for r in rows], [["current 6.18", "edge 7.3"]])
