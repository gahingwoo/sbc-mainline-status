import tempfile
import unittest
from pathlib import Path

from sbcml.patches import read_patch

QUILT = """From: Someone <someone@example.org>
Subject: [PATCH] arm64: dts: rockchip: add LED to NanoPi R5S

--- a/arch/arm64/boot/dts/rockchip/rk3568-nanopi-r5s.dts
+++ b/arch/arm64/boot/dts/rockchip/rk3568-nanopi-r5s.dts
@@ -1,3 +1,4 @@
 /dts-v1/;
+/* led */
 #include "rk3568.dtsi"
 / {
--- a/drivers/leds/leds-gpio.c
+++ b/drivers/leds/leds-gpio.c
@@ -1,1 +1,1 @@
-a
+b
"""


class Quilt(unittest.TestCase):
    def test_quilt_patch_without_diff_git(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "100-led.patch"
            p.write_text(QUILT)
            r = read_patch(p)
            self.assertEqual(r["files"], ["arch/arm64/boot/dts/rockchip/rk3568-nanopi-r5s.dts"])
            self.assertEqual(r["key"], "arm64: dts: rockchip: add led to nanopi r5s")
            self.assertNotIn("leds-gpio", r["diff"])


SERIES = """From 1111111111111111111111111111111111111111 Mon Sep 17 00:00:00 2001
From: A <a@example.org>
Subject: [PATCH 1/2] accel/rocket: request the core clocks by name

---
diff --git a/drivers/accel/rocket/rocket_core.c b/drivers/accel/rocket/rocket_core.c
--- a/drivers/accel/rocket/rocket_core.c
+++ b/drivers/accel/rocket/rocket_core.c
@@ -1,1 +1,1 @@
-a
+b
--
2.43.0

From 2222222222222222222222222222222222222222 Mon Sep 17 00:00:00 2001
From: A <a@example.org>
Subject: [PATCH 2/2] arm64: dts: rockchip: add NPU (RKNN) nodes to rk3576

---
diff --git a/arch/arm64/boot/dts/rockchip/rk3576.dtsi b/arch/arm64/boot/dts/rockchip/rk3576.dtsi
--- a/arch/arm64/boot/dts/rockchip/rk3576.dtsi
+++ b/arch/arm64/boot/dts/rockchip/rk3576.dtsi
@@ -1,1 +1,2 @@
 / {
+npu {};
--
2.43.0
"""


class Series(unittest.TestCase):
    def test_a_file_of_several_patches_is_split(self):
        from sbcml.patches import read_patches
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "rk3576-npu-v14.patch"
            p.write_text(SERIES)
            r = read_patches(p)
            self.assertEqual([x["subject"] for x in r], ["[PATCH 2/2] arm64: dts: rockchip: add NPU (RKNN) nodes to rk3576"])
            self.assertEqual(r[0]["file"], "rk3576-npu-v14.patch (2/2)")
            self.assertNotIn("rocket_core", r[0]["diff"])
