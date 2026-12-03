import unittest

from sbcml.derive import classify


class Classify(unittest.TestCase):
    def test_broadcom_v3d_and_dwc2(self):
        idx = {"brcm,bcm2835-v3d": "display/brcm,bcm2835-v3d.yaml", "brcm,bcm2835-usb": "usb/dwc2.yaml",
               "brcm,bcm2835-vc4": "display/brcm,bcm2835-vc4.yaml"}
        self.assertEqual(classify(["brcm,bcm2835-v3d"], idx, "/soc/v3d@7ec00000"), "gpu")
        self.assertEqual(classify(["brcm,bcm2835-usb"], idx, "/soc/usb@7e980000"), "usb_otg")
        self.assertEqual(classify(["brcm,bcm2835-vc4"], idx, "/gpu"), "display")

    def test_mediatek_video_decoder_not_jpeg(self):
        idx = {"mediatek,mt8195-vcodec-dec": "media/mediatek,vcodec-subdev-decoder.yaml",
               "mediatek,mt8195-jpgdec": "media/mediatek,mt8195-jpegdec.yaml"}
        self.assertEqual(classify(["mediatek,mt8195-vcodec-dec"], idx, "/soc/video-codec@18000000"), "vdec")
        self.assertIsNone(classify(["mediatek,mt8195-jpgdec"], idx, "/soc/jpeg-decoder@1a040000"))

    def test_imx_chipidea_usb(self):
        idx = {"fsl,imx8mm-usb": "usb/chipidea,usb2-imx.yaml"}
        self.assertEqual(classify(["fsl,imx8mm-usb", "fsl,imx7d-usb"], idx, "/soc@0/usb@32e40000"), "usb_otg")

    def test_qualcomm_adreno_and_venus(self):
        idx = {"qcom,adreno-630.2": "display/msm/gpu.yaml", "qcom,adreno-gmu-630.2": "display/msm/gmu.yaml",
               "qcom,sdm845-venus-v2": "media/qcom,sdm845-venus-v2.yaml"}
        self.assertEqual(classify(["qcom,adreno-630.2", "qcom,adreno"], idx, "/soc@0/gpu@5000000"), "gpu")
        self.assertNotEqual(classify(["qcom,adreno-gmu-630.2", "qcom,adreno-gmu"], idx, "/soc@0/gmu@506a000"), "gpu")
        self.assertEqual(classify(["qcom,sdm845-venus-v2"], idx, "/soc@0/video-codec@aa00000"), "vdec")

    def test_tegra_xusb(self):
        idx = {"nvidia,tegra210-xusb": "usb/nvidia,tegra210-xusb.yaml", "nvidia,tegra210-xusb-padctl": "phy/nvidia,tegra210-xusb-padctl.yaml"}
        self.assertEqual(classify(["nvidia,tegra210-xusb"], idx, "/usb@70090000"), "usb3")
        self.assertNotEqual(classify(["nvidia,tegra210-xusb-padctl"], idx, "/padctl@7009f000"), "usb3")


class Syscon(unittest.TestCase):
    def test_grf_named_npu_is_not_the_npu(self):
        idx = {"rockchip,rk3576-npu-grf": "soc/rockchip/grf.yaml"}
        self.assertIsNone(classify(["rockchip,rk3576-npu-grf", "syscon"], idx, "/syscon@26018000"))


def _tree(path, props, status="okay"):
    return {"nodes": {path: {"compatible": ["x,mmc"], "status": status, "phys": [], "remote": [],
                             "props": {k: b"" for k in props}}}, "labels": {}}


def _seq(tree, compatible):
    """Point the controller's mmc-pwrseq at a pwrseq node of this compatible."""
    ph = b"\0\0\0\x07"
    for n in tree["nodes"].values():
        if "mmc-pwrseq" in n["props"]:
            n["props"]["mmc-pwrseq"] = ph
    tree["nodes"]["/pwrseq"] = {"compatible": [compatible], "status": "okay", "phys": [], "remote": [], "props": {"phandle": ph}}
    return tree


class MmcRole(unittest.TestCase):
    def test_roles_from_board_properties(self):
        from sbcml.derive import mmc_role
        p = "/soc/mmc@1"
        self.assertEqual(mmc_role(p, [_tree(p, ["non-removable", "no-sd", "no-sdio"])]), "emmc")
        self.assertEqual(mmc_role(p, [_seq(_tree(p, ["non-removable", "mmc-pwrseq"]), "mmc-pwrseq-simple")]), "sdio_wifi")
        # the same property on an eMMC: its reset line (Amlogic's emmc_pwrseq)
        self.assertEqual(mmc_role(p, [_seq(_tree(p, ["cap-mmc-highspeed", "mmc-pwrseq"]), "mmc-pwrseq-emmc")]), "emmc")
        self.assertEqual(mmc_role(p, [_tree(p, ["cd-gpios", "cap-sd-highspeed"])]), "sd")

    def test_sdio_irq_alone_is_an_sd_slot(self):
        # Allwinner's dtsi gives mmc0, the SD slot, cap-sdio-irq
        from sbcml.derive import mmc_role
        p = "/soc/mmc@4020000"
        self.assertEqual(mmc_role(p, [_tree(p, ["cap-sdio-irq", "cap-sd-highspeed", "broken-cd"])]), "sd")

    def test_disabled_says_nothing(self):
        from sbcml.derive import mmc_role
        p = "/soc/mmc@1"
        self.assertIsNone(mmc_role(p, [_tree(p, ["cd-gpios"], status="disabled")]))

    def test_boards_that_differ_give_both(self):
        # BCM2711's emmc2: Pi 4B's SD slot (broken-cd), CM4's eMMC
        from sbcml.derive import mmc_role
        p = "/emmc2bus/mmc@7e340000"
        self.assertEqual(mmc_role(p, [_tree(p, ["broken-cd"]), _tree(p, ["broken-cd", "mmc-hs200-1_8v"])]), "sd_emmc")


class Group(unittest.TestCase):
    def test_soc_compatible_groups(self):
        from sbcml.derive import _group
        self.assertEqual(_group(["radxa,rock-4d", "rockchip,rk3576"]), ("rk3576", "rockchip,rk3576"))
        self.assertEqual(_group(["fsl,s32v234-evb", "fsl,s32v234"]), ("s32v234", "fsl,s32v234"))
        # a vendor no pattern knows yet still groups by its SoC compatible
        self.assertEqual(_group(["acme,board", "acme,zx9000"]), ("zx9000", "acme,zx9000"))
        self.assertIsNone(_group(["acme,board"]))


class NotCovered(unittest.TestCase):
    def test_glue_or_inner_controller_counts_as_named(self):
        from sbcml.spec import not_covered
        idx = {"x,dwc3": "usb/snps,dwc3.yaml", "x,gpu": "gpu/arm,mali-bifrost.yaml"}
        nodes = {"/soc/usb@1": {"compatible": ["x,glue"], "props": {}}, "/soc/usb@1/usb@2": {"compatible": ["x,dwc3"], "props": {}},
                 "/soc/gpu@3": {"compatible": ["x,gpu"], "props": {}}}
        tree = {"nodes": nodes, "labels": {"usb0": "/soc/usb@1", "gpu": "/soc/gpu@3"}}
        fm = {"features": [{"id": "usb3", "requires": ["usb0"]}]}
        self.assertEqual(not_covered(fm, [("b.dts", tree)], idx, set(nodes), set(nodes)), ["gpu (gpu)"])


class MergeMap(unittest.TestCase):
    def test_overrides_on_derived(self):
        from sbcml.derive import merge_map
        derived = {"soc": "x", "features": [
            {"id": "hdmi", "name": "HDMI output", "requires": ["hdmi", "vop"]},
            {"id": "pcie", "name": "PCIe", "any_of": [["pcie3x4"], ["pcie2x1"]]},
            {"id": "mmc", "name": "SD, eMMC or SDIO", "requires": ["sdhci"]},
            {"id": "adc", "name": "ADC", "requires": ["saradc"]}]}
        override = {"soc": "x", "title": "X", "base": "derived", "drop": ["adc"], "features": [
            {"id": "hdmi", "name": "HDMI output (HDMI0)"},
            {"id": "pcie3", "name": "PCIe 3.0", "requires": ["pcie3x4"]},
            {"id": "emmc", "name": "eMMC", "requires": ["sdhci"]},
            {"id": "npu", "name": "NPU", "requires": ["rknn_core_0"]}]}
        labels = {"hdmi": "/hdmi@1", "vop": "/vop@2", "pcie3x4": "/pcie@3", "pcie2x1": "/pcie@4", "sdhci": "/mmc@5"}
        m = merge_map(derived, override, labels)
        by = {f["id"]: f for f in m["features"]}
        self.assertEqual(by["hdmi"], {"id": "hdmi", "name": "HDMI output (HDMI0)", "requires": ["hdmi", "vop"]})  # renamed only
        self.assertEqual(by["pcie"]["requires"], ["pcie2x1"])  # pcie3x4 taken by pcie3
        self.assertNotIn("mmc", by)  # its only node taken by emmc
        self.assertNotIn("adc", by)  # dropped
        self.assertIn("npu", by)  # added
        self.assertEqual(m["title"], "X")
        self.assertNotIn("base", m)


class Spelling(unittest.TestCase):
    def test_maker_spelling_and_prefix(self):
        from sbcml.derive import spell
        names = {"imx8mp": "i.MX8MP", "imx93": "i.MX93", "rk3588": "RK3588"}
        self.assertEqual(spell("IMX8MP", names), "i.MX8MP")
        # not written in the bindings: the prefix every other i.MX takes
        self.assertEqual(spell("IMX93 / IMX93W", names), "i.MX93 / i.MX93W")
        self.assertEqual(spell("RK3588 / RK3588S", names), "RK3588 / RK3588S")
        self.assertEqual(spell("SM8650", names), "SM8650")
