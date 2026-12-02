import tempfile
import unittest
from pathlib import Path

from sbcml.openwrt import devices, pair

MAKEFILE = "KERNEL_PATCHVER:=6.18\n"
IMAGE = """
define Device/Default
  SUNXI_DTS_DIR := allwinner/
  SUNXI_DTS = $$(SUNXI_DTS_DIR)$$(SOC)-$(lastword $(subst _, ,$(1)))
endef

define Device/sun50i-h618
  SOC := sun50i-h618
endef
"""
MK = """
define Device/xunlong_orangepi-zero3
  DEVICE_VENDOR := Xunlong
  DEVICE_MODEL := Orange Pi Zero 3
  $(Device/sun50i-h618)
endef
TARGET_DEVICES += xunlong_orangepi-zero3
"""
PI = (
    "define Device/rpi-4\n"
    "  DEVICE_MODEL := 4B\n"
    "  DEVICE_DTS := " + chr(92) + "\n"
    "\tbroadcom/bcm2711-rpi-4-b " + chr(92) + "\n"
    "\tbroadcom/bcm2711-rpi-400\n"
    "endef\n"
    "ifeq ($(SUBTARGET),bcm2711)\n"
    "  TARGET_DEVICES += rpi-4\n"
    "endif\n"
)


class OpenWrt(unittest.TestCase):
    def test_default_block_idiom_and_subtarget(self):
        with tempfile.TemporaryDirectory() as td:
            for t, files in (("sunxi", {"Makefile": IMAGE, "cortexa53.mk": MK}), ("bcm27xx", {"Makefile": PI})):
                img = Path(td) / "target/linux" / t / "image"
                img.mkdir(parents=True)
                (img.parent / "Makefile").write_text(MAKEFILE)
                for n, text in files.items():
                    (img / n).write_text(text)
            devs = {d["id"]: d for d in devices(Path(td))}
            self.assertEqual(devs["xunlong_orangepi-zero3"]["trees"], ["allwinner/sun50i-h618-orangepi-zero3"])
            self.assertEqual(devs["xunlong_orangepi-zero3"]["target"], "sunxi/cortexa53")
            self.assertEqual(devs["rpi-4"]["target"], "bcm27xx/bcm2711")
            p = pair(list(devs.values()), set(), {"sun50i-h618-orangepi-zero3", "bcm2711-rpi-4-b"})
            self.assertEqual(sorted(p), ["bcm2711-rpi-4-b", "sun50i-h618-orangepi-zero3"])


class Judged(unittest.TestCase):
    def test_cached_until_inputs_change(self):
        import json
        import subprocess
        from unittest import mock
        from sbcml import openwrt
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / "work/openwrt"
            repo.mkdir(parents=True)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
            (root / "cache").mkdir()
            pairs = {"b": [{"target": "rockchip/armv8", "kernel": "6.18"}]}
            res = {"b": {"rockchip/armv8": {"features": {"hdmi": "described"}, "base": "v6.18", "failed": []}}}
            with mock.patch.object(openwrt, "judge", return_value=res) as j:
                openwrt.update_judged(root, root / "cache", pairs, {"b": {"soc": "x"}})
                openwrt.update_judged(root, root / "cache", pairs, {"b": {"soc": "x"}})
                self.assertEqual(j.call_count, 1)
                openwrt.update_judged(root, root / "cache", pairs, {"b": {"soc": "y"}})
                self.assertEqual(j.call_count, 2)
            self.assertEqual(json.loads((root / "cache/openwrt-judged.json").read_text())["boards"], res)
