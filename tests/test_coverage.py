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

    def test_no_vendor_or_too_little_cannot_say(self):
        self.assertEqual(coverage(ML, rec(edge=FULL))["state"], "unknown")
        few = dict(list(FULL.items())[:COVER_MIN - 1])
        self.assertEqual(coverage(ML, rec(vendor=few))["state"], "unknown")

    def test_vendor_kernel_from_source(self):
        self.assertTrue(vendor_kernel("vendor", {}))
        self.assertTrue(vendor_kernel("legacy", {"KERNELSOURCE": "https://github.com/armbian/linux-rockchip.git"}))
        self.assertFalse(vendor_kernel("legacy", {}))
        self.assertFalse(vendor_kernel("current", {"KERNELSOURCE": "${MAINLINE_KERNEL_SOURCE}"}))
