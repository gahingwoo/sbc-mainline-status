import unittest

from sbcml.build import driver_name
from sbcml.mesa import _MODEL, first_support


class Accel(unittest.TestCase):
    def test_driver_names(self):
        self.assertEqual(driver_name("drivers/gpu/drm/panthor/panthor_drv.c"), "panthor")
        self.assertEqual(driver_name("drivers/accel/rocket/rocket_drv.c"), "rocket")
        self.assertEqual(driver_name("drivers/media/platform/verisilicon/hantro_drv.c"), "hantro")
        self.assertEqual(driver_name("drivers/staging/media/meson/vdec/vdec.c"), "meson")

    def test_mesa_models_and_first_release(self):
        old = 'MODEL(0x860, 0, "T860",    "T86x", NO_ANISO, 8192, {}),'
        new = 'VALHALL_MODEL(PAN_PROD_ID(10, 8, 7), 0, "G610", "TODx", MODEL_ANISO(ALL),'
        self.assertEqual(_MODEL.findall(old + "\n" + new), ["T860", "G610"])
        m = {"mesa-24.1.0": {"panfrost": ["Mali-G610", "Mali-T860"]}, "mesa-22.0.0": {"panfrost": ["Mali-T860"], "lima": True}}
        self.assertEqual(first_support(m), {"Mali-T860": "mesa-22.0.0", "lima": "mesa-22.0.0", "Mali-G610": "mesa-24.1.0"})
