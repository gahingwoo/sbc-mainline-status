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


class PatchworkHash(unittest.TestCase):
    def test_hash_ignores_line_numbers_and_signature(self):
        from sbcml.patches import pw_hash
        a = ("Subject: [PATCH] x\n---\n f | 1 +\n\ndiff --git a/arch/f.dts b/arch/f.dts\nindex 1..2 100644\n"
             "--- a/arch/f.dts\n+++ b/arch/f.dts\n@@ -10,3 +10,4 @@ node {\n a\n+b\n c\n-- \n2.43.0\n")
        b = a.replace("@@ -10,3 +10,4 @@ node {", "@@ -99,3 +99,4 @@").replace("Subject: [PATCH] x", "Subject: [PATCH v2] y").replace("2.43.0", "2.50.1")
        self.assertEqual(pw_hash(a), pw_hash(b))
        self.assertNotEqual(pw_hash(a), pw_hash(a.replace("+b", "+c")))


class DriverPatches(unittest.TestCase):
    def test_parse_driver_part(self):
        from sbcml.patches import parse_patch
        text = ("Subject: [PATCH] accel/rocket: x\n\n---\n"
                "diff --git a/drivers/accel/rocket/rocket_core.c b/drivers/accel/rocket/rocket_core.c\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n"
                "diff --git a/arch/arm64/boot/dts/rockchip/rk3576.dtsi b/arch/arm64/boot/dts/rockchip/rk3576.dtsi\n--- a/y\n+++ b/y\n@@ -1 +1 @@\n-a\n+b\n")
        self.assertEqual(parse_patch(text, "x.patch", "driver")["files"], ["drivers/accel/rocket/rocket_core.c"])
        self.assertEqual(parse_patch(text, "x.patch")["files"], ["arch/arm64/boot/dts/rockchip/rk3576.dtsi"])

    def test_projects_from_maintainers(self):
        from sbcml.patches import _covers, projects_for
        self.assertTrue(_covers("drivers/accel/", "drivers/accel/rocket/rocket_core.c"))
        self.assertTrue(_covers("drivers/*/rockchip*", "drivers/phy/rockchip-x.c"))
        self.assertFalse(_covers("drivers/acc", "drivers/accel/x.c"))
        secs = [{"F": ["*"], "X": [], "L": ["linux-kernel@vger.kernel.org"], "Q": []},
                {"F": ["drivers/accel/"], "X": [], "L": ["dri-devel@lists.freedesktop.org"], "Q": []},
                {"F": ["drivers/accel/rocket/"], "X": [], "L": [], "Q": ["https://patchwork.kernel.org/project/rocket/list/"]}]
        projects = {"dri-devel@lists.freedesktop.org": 21, "link:rocket": 7, "linux-kernel@vger.kernel.org": 15}
        # the most specific section first, LKML never, the vendor's last
        self.assertEqual(projects_for(["drivers/accel/rocket/rocket_core.c"], secs, projects, 131), [7, 21, 131])
