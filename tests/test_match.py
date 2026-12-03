import unittest

from sbcml.match import match_boards


def board(name, **v):
    v.setdefault("BOARD_NAME", name)
    return {"BOARD": name, "BOARD_SUPPORT_LEVEL": "csc", "BOARD_POSSIBLE_BRANCHES": ["edge"],
            "BOARD_TOP_LEVEL_VARS": {"BOARDFAMILY": "rockchip64", **v}}


MAINLINE = {
    "rockchip/rk3399-rock-4c-plus.dts": ["radxa,rock-4c-plus", "rockchip,rk3399"],
    "rockchip/rk3399-rock-pi-4c.dts": ["radxa,rockpi4c", "radxa,rockpi4", "rockchip,rk3399"],
    "rockchip/rk3399-orangepi.dts": ["rockchip,rk3399-orangepi", "rockchip,rk3399"],
    "rockchip/rk3588s-orangepi-5.dts": ["xunlong,orangepi-5", "rockchip,rk3588s"],
    "rockchip/rk3566-orangepi-3b-v1.1.dts": ["xunlong,orangepi-3b-v1.1", "xunlong,orangepi-3b", "rockchip,rk3566"],
    "rockchip/rk3566-orangepi-3b-v2.1.dts": ["xunlong,orangepi-3b-v2.1", "xunlong,orangepi-3b", "rockchip,rk3566"],
    "rockchip/rk3399-kobol-helios64.dts": ["kobol,helios64", "rockchip,rk3399"],
}


class Tiers(unittest.TestCase):
    def match(self, inv, uboot=None):
        return match_boards(inv, MAINLINE, {}, ["*"], uboot or {})

    def test_uboot_names_the_tree(self):
        r = self.match({"rockpi-4cplus": board("rockpi-4cplus", BOOTCONFIG="rock-4c-plus-rk3399_defconfig")},
                       {"rock-4c-plus-rk3399_defconfig": "rockchip/rk3399-rock-4c-plus"})
        self.assertEqual((r["rockpi-4cplus"]["tier"], r["rockpi-4cplus"]["dts"]), ("u", "rockchip/rk3399-rock-4c-plus.dts"))

    def test_one_product_split_into_revisions_links_all(self):
        r = self.match({"orangepi3b": board("orangepi3b", BOARD_NAME="Orange Pi 3B", BOARD_VENDOR="xunlong",
                                            BOOTCONFIG="orangepi-3b-rk3566_defconfig", BOARDFAMILY="rk35xx")},
                       {"orangepi-3b-rk3566_defconfig": "rk3566-orangepi-3b"})
        self.assertEqual(r["orangepi3b"]["tier"], "c")
        self.assertEqual(r["orangepi3b"]["dts_all"], ["rockchip/rk3566-orangepi-3b-v1.1.dts", "rockchip/rk3566-orangepi-3b-v2.1.dts"])

    def test_name_needs_same_soc_and_its_numbers(self):
        r = self.match({"orangepi4": board("orangepi4", BOOTCONFIG="orangepi-4-rk3399_defconfig")})
        self.assertIsNone(r["orangepi4"]["dts"])  # not rk3399-orangepi (no 4), not rk3588s-orangepi-5 (other SoC)

    def test_name_match_when_clear(self):
        r = self.match({"helios64": board("helios64", BOOTCONFIG="helios64-rk3399_defconfig", BOARD_VENDOR="kobol")})
        self.assertEqual(r["helios64"]["dts"], "rockchip/rk3399-kobol-helios64.dts")

    def test_no_soc_no_name_match(self):
        r = self.match({"helios64": board("helios64")})
        self.assertIsNone(r["helios64"]["dts"])

    def test_borrowed_uboot_is_not_the_board(self):
        main = dict(MAINLINE, **{"rockchip/rk3588s-coolpi-4b.dts": ["coolpi,pi-4b", "rockchip,rk3588s"]})
        r = match_boards({"armsom-sige7s": board("armsom-sige7s", BOOTCONFIG="coolpi-4b-rk3588s_defconfig", BOARDFAMILY="rk35xx")},
                         main, {}, ["*"], {"coolpi-4b-rk3588s_defconfig": "rockchip/rk3588s-coolpi-4b"})
        self.assertIsNone(r["armsom-sige7s"]["dts"])

    def test_one_file_many_products(self):
        main = {"rockchip/rk3588s-nanopi-r6s.dts": ["friendlyarm,nanopi-r6s", "rockchip,rk3588s"],
                "rockchip/rk3588s-nanopi-r6c.dts": ["friendlyarm,nanopi-r6c", "rockchip,rk3588s"],
                "rockchip/rk3588-nanopc-t6.dts": ["friendlyarm,nanopc-t6", "rockchip,rk3588"],
                "rockchip/rk3588-nanopi-r6x.dts": ["friendlyarm,nanopi-r6x", "rockchip,rk3588"]}
        inv = {"friendlyelec-rk3588": board("friendlyelec-rk3588", BOARD_NAME="NanoPi R6/M6, NanoPC T6", BOARD_VENDOR="friendlyelec",
                                            BOOT_SOC="rk3588", BOARDFAMILY="rk35xx"),
               # teaches friendlyelec ~ friendlyarm
               "nanopi-r6s": board("nanopi-r6s", BOARD_VENDOR="friendlyelec", BOOT_FDT_FILE="rockchip/rk3588s-nanopi-r6s.dtb")}
        r = match_boards(inv, main, {}, ["*"], {})
        self.assertEqual(r["friendlyelec-rk3588"]["dts_all"], sorted(main))

    def test_same_name_other_maker_is_not_it(self):
        main = {"rockchip/rk3588s-khadas-edge2.dts": ["khadas,edge2", "rockchip,rk3588s"]}
        r = match_boards({"mixtile-edge2": board("mixtile-edge2", BOARD_NAME="Edge 2", BOARD_VENDOR="mixtile",
                                                 BOOT_FDT_FILE="rockchip/rk3568-mixtile-edge2.dtb", BOARDFAMILY="rk35xx")},
                         main, {}, ["*"], {})
        self.assertIsNone(r["mixtile-edge2"]["dts"])

    def test_sibling_uboot_is_not_the_board(self):
        from sbcml.match import names_agree
        self.assertFalse(names_agree("rock-5t", "rk3588-rock-5b"))
        self.assertFalse(names_agree("rock-2f", "rk3528-rock-2a"))
        self.assertTrue(names_agree("rockpi-4cplus", "rk3399-rock-4c-plus"))
        self.assertTrue(names_agree("khadas-edge", "rk3399-khadas-edge-v"))

    def test_board_named_after_its_maker(self):
        main = {"allwinner/sun50i-a64-pine64.dts": ["pine64,pine64", "allwinner,sun50i-a64"],
                "allwinner/sun50i-a64-pine64-plus.dts": ["pine64,pine64-plus", "allwinner,sun50i-a64"]}
        inv = {"pine64": board("pine64", BOARD_NAME="Pine A64 / A64+", BOARD_VENDOR="pine64", BOARDFAMILY="sun50iw1",
                               BOOTCONFIG="pine64_plus_defconfig")}
        r = match_boards(inv, main, {}, ["*"], {"pine64_plus_defconfig": "sun50i-a64-pine64-plus"})
        self.assertEqual(r["pine64"]["dts_all"], ["allwinner/sun50i-a64-pine64.dts"])


class ChipInName(unittest.TestCase):
    def test_sopine_by_uboot_with_chip_in_name(self):
        main = {"allwinner/sun50i-a64-sopine-baseboard.dts": ["pine64,sopine-baseboard", "pine64,sopine", "allwinner,sun50i-a64"]}
        inv = {"pine64so": board("pine64so", BOARD_NAME="SoPine A64", BOARD_VENDOR="pine64", BOARDFAMILY="sun50iw1",
                                 BOOTCONFIG="sopine_baseboard_defconfig")}
        r = match_boards(inv, main, {}, ["*"], {"sopine_baseboard_defconfig": "sun50i-a64-sopine-baseboard"})
        self.assertEqual(r["pine64so"]["dts"], "allwinner/sun50i-a64-sopine-baseboard.dts")


class MakerLine(unittest.TestCase):
    def test_raspberry_pi_image_covers_the_line(self):
        main = {"broadcom/bcm2711-rpi-4-b.dts": ["raspberrypi,4-model-b", "brcm,bcm2711"],
                "broadcom/bcm2712-rpi-5-b.dts": ["raspberrypi,5-model-b", "brcm,bcm2712"],
                "rockchip/rk3399-rock-pi-4b.dts": ["radxa,rockpi4b", "rockchip,rk3399"]}
        inv = {"rpi4b": board("rpi4b", BOARD_NAME="Raspberry Pi", BOARD_VENDOR="rpi-foundation", BOARDFAMILY="bcm2711")}
        r = match_boards(inv, main, {}, ["*"], {})
        self.assertEqual(r["rpi4b"]["tier"], "m")
        self.assertEqual(r["rpi4b"]["dts_all"], ["broadcom/bcm2711-rpi-4-b.dts", "broadcom/bcm2712-rpi-5-b.dts"])


class OtherChipName(unittest.TestCase):
    def test_pocketbeagle2_named_for_its_exact_chip(self):
        main = {"ti/k3-am62-pocketbeagle2.dts": ["beagle,am62-pocketbeagle2", "ti,am625"]}
        inv = {"pocketbeagle2": board("pocketbeagle2", BOARD_NAME="PocketBeagle 2", BOARD_VENDOR="beagleboard",
                                      BOARDFAMILY="k3-beagle", BOOT_FDT_FILE="ti/k3-am6232-pocketbeagle2.dtb")}
        r = match_boards(inv, main, {}, ["*"], {})
        self.assertEqual((r["pocketbeagle2"]["dts"], r["pocketbeagle2"]["tier"]), ("ti/k3-am62-pocketbeagle2.dts", "1p"))


class ArmbianUboot(unittest.TestCase):
    def test_armbian_patch_names_the_tree(self):
        r = match_boards({"rockpi-4cplus": board("rockpi-4cplus", BOOTCONFIG="rock-4c-plus-rk3399_defconfig")},
                         MAINLINE, {}, ["*"], {"rock-4c-plus-rk3399_defconfig": None},
                         {"rock-4c-plus-rk3399_defconfig": "rockchip/rk3399-rock-4c-plus"})
        self.assertEqual((r["rockpi-4cplus"]["tier"], r["rockpi-4cplus"]["dts"]), ("ua", "rockchip/rk3399-rock-4c-plus.dts"))

    def test_reads_patches_and_skips_disagreement(self):
        import subprocess
        import tempfile
        from pathlib import Path
        from sbcml.armbian import armbian_uboot_trees
        with tempfile.TemporaryDirectory() as d:
            a = Path(d)
            subprocess.run(["git", "init", "-q", str(a)], check=True)
            (a / "patch/u-boot/v1/board_x").mkdir(parents=True)
            (a / "patch/u-boot/v1/board_x/add.patch").write_text(
                "diff --git a/configs/x_defconfig b/configs/x_defconfig\n--- /dev/null\n+++ b/configs/x_defconfig\n"
                '+CONFIG_DEFAULT_DEVICE_TREE="allwinner/sun50i-h618-x"\n'
                "diff --git a/configs/y_defconfig b/configs/y_defconfig\n--- /dev/null\n+++ b/configs/y_defconfig\n"
                '+CONFIG_DEFAULT_DEVICE_TREE="rockchip/rk3328-y"\n')
            (a / "patch/u-boot/v2").mkdir(parents=True)
            (a / "patch/u-boot/v2/other.patch").write_text(
                "diff --git a/configs/x_defconfig b/configs/x_defconfig\n+++ b/configs/x_defconfig\n"
                '+CONFIG_DEFAULT_DEVICE_TREE="sun50i-h618-x"\n'
                "diff --git a/configs/y_defconfig b/configs/y_defconfig\n+++ b/configs/y_defconfig\n"
                '+CONFIG_DEFAULT_DEVICE_TREE="rockchip/rk3328-roc-cc"\n')
            out = armbian_uboot_trees(a, {"x_defconfig", "y_defconfig"})
        self.assertEqual(out, {"x_defconfig": "allwinner/sun50i-h618-x"})  # y: two patches, two trees
