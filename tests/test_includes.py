import unittest

from sbcml.includes import include_tree

LINES = '''# 1 "arch/arm64/boot/dts/rockchip/b.dts"
# 1 "<built-in>" 1
# 1 "<built-in>" 2
# 1 "arch/arm64/boot/dts/rockchip/b.dts" 2
# 1 "scripts/dtc/include-prefixes/dt-bindings/gpio/gpio.h" 1
# 2 "arch/arm64/boot/dts/rockchip/b.dts" 2
# 1 "arch/arm64/boot/dts/rockchip/module.dtsi" 1
# 1 "arch/arm64/boot/dts/rockchip/soc.dtsi" 1
# 1 "arch/arm64/boot/dts/rockchip/soc-pinctrl.dtsi" 1
# 9 "arch/arm64/boot/dts/rockchip/soc.dtsi" 2
# 4 "arch/arm64/boot/dts/rockchip/module.dtsi" 2
# 3 "arch/arm64/boot/dts/rockchip/b.dts" 2
# 1 "arch/arm64/boot/dts/rockchip/opp.dtsi" 1
# 4 "arch/arm64/boot/dts/rockchip/b.dts" 2'''.splitlines()


class Includes(unittest.TestCase):
    def test_tree_from_line_markers(self):
        self.assertEqual(include_tree(LINES, "arch/arm64/boot/dts/rockchip/b.dts"),
                         ["rockchip/b.dts", [["rockchip/module.dtsi", [["rockchip/soc.dtsi", [["rockchip/soc-pinctrl.dtsi", []]]]]],
                                             ["rockchip/opp.dtsi", []]]])
