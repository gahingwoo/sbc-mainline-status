import unittest

from sbcml.build import device_kind, is_sbc


def tree(roots, *compats, chassis=None):
    return {"root_compatible": roots, "chassis": chassis,
            "nodes": {f"/n{i}": {"compatible": [c], "status": "okay"} for i, c in enumerate(compats)}}


class DeviceKind(unittest.TestCase):
    def test_chassis_first(self):
        self.assertEqual(device_kind(tree(["pine64,pinebook-pro"], chassis="laptop")), "laptop")

    def test_battery_gamepad_own_screen(self):
        self.assertEqual(device_kind(tree(["hardkernel,rk3326-odroid-go2"], "simple-battery", "adc-joystick")), "battery")
        self.assertEqual(device_kind(tree(["hardkernel,odroid-go-ultra"], "adc-joystick")), "gamepad")
        self.assertEqual(device_kind(tree(["anbernic,rg351v", "rockchip,rk3326"], "anbernic,rg351v-panel")), "screen")

    def test_dev_board_with_generic_panel_is_a_board(self):
        b = tree(["rockchip,rk3588s-evb1-v10", "rockchip,rk3588s"], "edp-panel", "x-powers,axp803-battery-power-supply")
        self.assertIsNone(device_kind(b))
        self.assertTrue(is_sbc(b))

    def test_disabled_battery_does_not_count(self):
        b = tree(["radxa,rock-5b"], "simple-battery")
        b["nodes"]["/n0"]["status"] = "disabled"
        self.assertTrue(is_sbc(b))


class Chromebooks(unittest.TestCase):
    def test_smart_battery_and_ec_keyboard(self):
        self.assertEqual(device_kind(tree(["google,ciri-sku0"], "sbs,sbs-battery")), "battery")
        self.assertEqual(device_kind(tree(["google,tomato-rev1"], "google,cros-ec-keyb")), "keyboard")


class QualcommDevices(unittest.TestCase):
    def test_input_framebuffer_backlight_surface(self):
        self.assertEqual(device_kind(tree(["lenovo,thinkpad-x13s"], "hid-over-i2c")), "input")
        self.assertEqual(device_kind(tree(["oneplus,billie2"], "simple-framebuffer")), "screen")
        self.assertEqual(device_kind(tree(["sony,akari-row"], "qcom,pmi8998-wled")), "screen")
        self.assertEqual(device_kind(tree(["microsoft,romulus13"], "microsoft,surface-sam")), "keyboard")
        self.assertIsNone(device_kind(tree(["thundercomm,db845c"], "qcom,pmi8998-lab-ibb", "qcom,pmic-glink")))
