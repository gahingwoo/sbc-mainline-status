import unittest

from sbcml.build import COVER_MIN, coverage, vendor_kernel


def rec(**branches):
    return [{"branches": {br: {"vendor_kernel": br == "vendor", "features": f} for br, f in branches.items()}}]


ML = {f: {"level": "described"} for f in "abcdef"} | {"npu": {"level": "absent"}}
FULL = {f: "described" for f in "abcde"}


class Coverage(unittest.TestCase):
    def test_covers_and_more_is_no_difference(self):
        self.assertEqual(coverage(ML, rec(vendor=FULL, edge={"a": "described"}))["state"], "covers")

    def test_missing_names_branch(self):
        c = coverage(ML, rec(vendor=FULL, edge={"npu": "described"}))
        self.assertEqual(c["missing"], [{"feature": "npu", "branches": ["edge"]}])

    def test_no_vendor_held_against_armbians_patches(self):
        # mainline-based branches only: what Armbian's patches add
        c = coverage(ML, rec(edge=FULL))
        self.assertEqual((c["state"], c["basis"]), ("covers", "patches"))
        c = coverage(ML, rec(current=FULL, edge={"npu": "described"}))
        self.assertEqual((c["state"], c["basis"], c["missing"]), ("missing", "patches", [{"feature": "npu", "branches": ["edge"]}]))
        # a vendor tree too thin to show the board: its branches alone are held, not it
        few = dict(list(FULL.items())[:COVER_MIN - 2]) | {"npu": "described"}
        c = coverage(ML, rec(vendor=few, edge=FULL))
        self.assertEqual((c["state"], c["basis"], c["branches"]), ("covers", "patches", ["edge"]))

    def test_nothing_to_hold(self):
        self.assertEqual(coverage(ML, [])["state"], "none")
        self.assertEqual(coverage(ML, rec(vendor={"a": "described"}))["state"], "unknown")

    def test_vendor_kernel_from_source(self):
        self.assertTrue(vendor_kernel("vendor", {}))
        self.assertTrue(vendor_kernel("legacy", {"KERNELSOURCE": "https://github.com/armbian/linux-rockchip.git"}))
        self.assertFalse(vendor_kernel("legacy", {}))
        self.assertFalse(vendor_kernel("current", {"KERNELSOURCE": "${MAINLINE_KERNEL_SOURCE}"}))
