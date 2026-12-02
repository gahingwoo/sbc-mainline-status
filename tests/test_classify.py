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
