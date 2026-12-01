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
