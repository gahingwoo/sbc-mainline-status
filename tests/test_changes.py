import json
import tempfile
import unittest
from pathlib import Path

from sbcml.changes import append, diff, is_empty


def doc(tag, boards):
    return {"sources": {"latest_tag": tag}, "boards": boards}


def board(bid, levels, kernels=None):
    arm = [{"id": "arm-" + bid, "branches": {br: {"kernel": k} for br, k in (kernels or {}).items()}}] if kernels else []
    return {"id": bid, "features": {f: {"level": l} for f, l in levels.items()}, "armbian": arm}


class Diff(unittest.TestCase):
    def test_nothing(self):
        d = doc("v7.3", [board("a", {"hdmi": "described"})])
        self.assertTrue(is_empty(diff(d, d)))

    def test_release_board_feature_kernel(self):
        old = doc("v7.3", [board("a", {"hdmi": "disabled", "pcie": "described"}, {"edge": "7.3.5"}), board("gone", {})])
        new = doc("v7.4", [board("a", {"hdmi": "described", "pcie": "described"}, {"edge": "7.3.6"}), board("b", {})])
        e = diff(old, new)
        self.assertEqual(e["new_release"], "v7.4")
        self.assertEqual(e["boards_added"], ["b"])
        self.assertEqual(e["boards_removed"], ["gone"])
        self.assertEqual(e["features"], [{"board": "a", "feature": "hdmi", "from": "disabled", "to": "described"}])
        self.assertEqual(e["armbian_kernels"], [{"board": "arm-a", "branch": "edge", "from": "7.3.5", "to": "7.3.6"}])

    def test_board_only_in_armbian(self):
        alone = lambda i, k: {"id": i, "branches": {"edge": {"kernel": k}}}
        old = {**doc("v7.3", [board("a", {})]), "armbian_only": [alone("x", "7.3.5"), alone("arm-b", "7.3.5")]}
        new = {**doc("v7.3", [board("a", {}), board("b", {}, {"edge": "7.3.6"})]), "armbian_only": [alone("x", "7.3.6"), alone("new", "7.3.6")]}
        e = diff(old, new)
        self.assertEqual(e["armbian_kernels"], [{"board": "x", "branch": "edge", "from": "7.3.5", "to": "7.3.6"}])
        self.assertEqual(e["armbian_paired"], [{"board": "arm-b", "page": "b"}])
        self.assertFalse(is_empty({"armbian_paired": e["armbian_paired"]}))

    def test_append_newest_first(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "changelog.json"
            append(p, {"latest_tag": "v7.3"}, "2026-12-01")
            append(p, {"latest_tag": "v7.4"}, "2027-02-01")
            log = json.loads(p.read_text())
        self.assertEqual([x["date"] for x in log], ["2027-02-01", "2026-12-01"])


if __name__ == "__main__":
    unittest.main()
