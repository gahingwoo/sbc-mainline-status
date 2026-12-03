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

    def test_what_mainline_had_at_the_base_is_not_a_patch(self):
        # R4S: mainline described HDMI until v7.2 (no connector); Armbian
        # current on v6.18 still has it from mainline, not from its patches
        ml = ML | {"hdmi": {"level": "disabled", "changes": [["v6.1", "described"], ["v7.2", "disabled"]]}}
        r = [{"branches": {"current": {"vendor_kernel": False, "mainline_tag": "v6.18", "features": {"hdmi": "described"}}}}]
        self.assertEqual(coverage(ml, r)["state"], "covers")
        r[0]["branches"]["current"]["mainline_tag"] = "v6.0"  # before mainline had it: Armbian's own
        self.assertEqual(coverage(ml, r)["missing"], [{"feature": "hdmi", "branches": ["current"]}])

    def test_nothing_to_hold(self):
        self.assertEqual(coverage(ML, [])["state"], "none")
        self.assertEqual(coverage(ML, rec(vendor={"a": "described"}))["state"], "unknown")

    def test_vendor_kernel_from_source(self):
        self.assertTrue(vendor_kernel("vendor", {}))
        self.assertTrue(vendor_kernel("legacy", {"KERNELSOURCE": "https://github.com/armbian/linux-rockchip.git"}))
        self.assertFalse(vendor_kernel("legacy", {}))
        self.assertFalse(vendor_kernel("current", {"KERNELSOURCE": "${MAINLINE_KERNEL_SOURCE}"}))
