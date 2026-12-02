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
