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

    def test_uboot_tree_not_in_kernel_links_nothing(self):
        r = self.match({"orangepi3b": board("orangepi3b", BOOTCONFIG="orangepi-3b-rk3566_defconfig", BOARDFAMILY="rk35xx")},
                       {"orangepi-3b-rk3566_defconfig": "rk3566-orangepi-3b"})
        self.assertIsNone(r["orangepi3b"]["dts"])  # v1.1 and v2.1 tie on name too

    def test_name_needs_same_soc_and_its_numbers(self):
        r = self.match({"orangepi4": board("orangepi4", BOOTCONFIG="orangepi-4-rk3399_defconfig")})
        self.assertIsNone(r["orangepi4"]["dts"])  # not rk3399-orangepi (no 4), not rk3588s-orangepi-5 (other SoC)

    def test_name_match_when_clear(self):
        r = self.match({"helios64": board("helios64", BOOTCONFIG="helios64-rk3399_defconfig", BOARD_VENDOR="kobol")})
        self.assertEqual((r["helios64"]["tier"], r["helios64"]["dts"]), ("2", "rockchip/rk3399-kobol-helios64.dts"))

    def test_no_soc_no_name_match(self):
        r = self.match({"helios64": board("helios64")})
        self.assertIsNone(r["helios64"]["dts"])

    def test_borrowed_uboot_is_not_the_board(self):
        main = dict(MAINLINE, **{"rockchip/rk3588s-coolpi-4b.dts": ["coolpi,pi-4b", "rockchip,rk3588s"]})
        r = match_boards({"armsom-sige7s": board("armsom-sige7s", BOOTCONFIG="coolpi-4b-rk3588s_defconfig", BOARDFAMILY="rk35xx")},
                         main, {}, ["*"], {"coolpi-4b-rk3588s_defconfig": "rockchip/rk3588s-coolpi-4b"})
        self.assertIsNone(r["armsom-sige7s"]["dts"])
