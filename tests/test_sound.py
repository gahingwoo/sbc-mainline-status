import shutil
import subprocess
import unittest

from sbcml.derive import classify, derive_soc, tree_links
from sbcml.dts import wiring
from sbcml.judge import judge_feature

IDX = {"amlogic,gx-sound-card": "sound/amlogic,gx-sound-card.yaml",
       "amlogic,g12a-tohdmitx": "sound/amlogic,g12a-tohdmitx.yaml",
       "amlogic,g12a-toacodec": "sound/amlogic,g12a-toacodec.yaml",
       "amlogic,t9015": "sound/amlogic,t9015.yaml",
       "amlogic,g12a-tdmout": "sound/amlogic,axg-tdm-formatters.yaml",
       "amlogic,meson-g12a-dw-hdmi": "display/amlogic,meson-dw-hdmi.yaml",
       "nvidia,tegra210-hda": "sound/nvidia,tegra30-hda.yaml",
       "fsl,imx8mp-hdmi-pai": "display/imx/fsl,imx8mp-hdmi-pai.yaml",
       "fsl,imx8mp-hdmi-pvi": "display/imx/fsl,imx8mp-hdmi-pvi.yaml",
       "mediatek,mt8195_mt6359": "sound/mediatek,mt8188-mt6359.yaml",
       "mediatek,mt8195-audio": "sound/mediatek,mt8195-afe-pcm.yaml"}

# a G12 board: dai-link-0 is TDM-B to the internal DAC's mux, dai-link-1
# tohdmitx to the HDMI TX, as ODROID-N2's card
DTS = """/dts-v1/;
/ {
    tdmout_b: tdm@1 { compatible = "amlogic,g12a-tdmout"; #sound-dai-cells = <0>; };
    tohdmitx: audio-controller@2 { compatible = "amlogic,g12a-tohdmitx"; #sound-dai-cells = <1>; };
    toacodec: audio-controller@3 { compatible = "amlogic,g12a-toacodec"; #sound-dai-cells = <1>; };
    hdmi_tx: hdmi@4 { compatible = "amlogic,meson-g12a-dw-hdmi"; #sound-dai-cells = <0>; };
    sound { compatible = "amlogic,gx-sound-card";
        dai-link-0 { sound-dai = <&tdmout_b>; codec-0 { sound-dai = <&toacodec 1>; }; };
        %s
    };
};
"""
HDMI_LINK = "dai-link-1 { sound-dai = <&tohdmitx 2>; codec { sound-dai = <&hdmi_tx>; }; };"


def blob(text):
    return subprocess.run(["dtc", "-q", "-@", "-I", "dts", "-O", "dtb"], input=text.encode(),
                          capture_output=True, check=True).stdout


class Classify(unittest.TestCase):
    def test_vendor_card_and_its_parts(self):
        self.assertEqual(classify(["amlogic,gx-sound-card"], IDX, "/sound"), "card")
        self.assertEqual(classify(["mediatek,mt8195_mt6359"], IDX, "/sound"), "card")
        self.assertEqual(classify(["amlogic,g12a-tohdmitx"], IDX, "/soc/audio-controller@744"), "i2s")
        self.assertEqual(classify(["mediatek,mt8195-audio"], IDX, "/soc/audio-controller@10890000"), "i2s")

    def test_toacodec_is_a_mux_t9015_the_dac(self):
        self.assertEqual(classify(["amlogic,g12a-toacodec"], IDX, "/soc/audio-controller@740"), "i2s")
        self.assertEqual(classify(["amlogic,t9015"], IDX, "/soc/audio-controller@32000"), "audio_codec")

    def test_tegra_hda_is_hdmi_audio(self):
        self.assertEqual(classify(["nvidia,tegra210-hda", "nvidia,tegra30-hda"], IDX, "/hda@70030000"), "hdmi_audio")

    def test_imx8mp_hdmi_bridges(self):
        self.assertEqual(classify(["fsl,imx8mp-hdmi-pai"], IDX, "/soc@0/bus@32c00000/audio-bridge@32fc4800"), "i2s")
        self.assertEqual(classify(["fsl,imx8mp-hdmi-pvi"], IDX, "/soc@0/bus@32c00000/display-bridge@32fc4000"), "display")


@unittest.skipUnless(shutil.which("dtc"), "needs dtc")
class Card(unittest.TestCase):
    def test_hdmi_link_gives_hdmi_audio(self):
        trees = [tree_links(blob(DTS % HDMI_LINK))]
        soc = {p for p, n in trees[0]["nodes"].items() if n["compatible"]}
        rows = [d for d in derive_soc(soc, trees, IDX) if d["kind"] == "hdmi_audio"]
        self.assertEqual([(d["node"], d["needs"]) for d in rows], [("/sound", ["/audio-controller@2", "/hdmi@4"])])

    def test_card_records_its_dais(self):
        nodes = {p: {"compatible": n["compatible"]} for p, n in tree_links(blob(DTS % ""))["nodes"].items() if n["compatible"]}
        wiring(blob(DTS % ""), nodes)
        self.assertEqual(sorted(nodes["/sound"]["dais"]), ["/audio-controller@3", "/tdm@1"])

    def test_card_without_hdmi_link_has_no_hdmi_audio(self):
        # ODROID-Go Ultra: a card, its links not to the HDMI TX
        b = {"nodes": {"/sound": {"compatible": ["amlogic,gx-sound-card"], "status": "okay", "dais": ["/tdm@1"]},
                       "/audio-controller@2": {"compatible": ["amlogic,g12a-tohdmitx"], "status": "okay"},
                       "/hdmi@4": {"compatible": ["amlogic,meson-g12a-dw-hdmi"], "status": "okay"}},
             "labels": {"tohdmitx": "/audio-controller@2", "hdmi_tx": "/hdmi@4"}, "wired": True}
        drv = {c: ["x"] for n in b["nodes"].values() for c in n["compatible"]}
        f = {"id": "hdmi_audio", "requires": ["/sound", "tohdmitx", "hdmi_tx"]}
        r = judge_feature(f, b, drv, mainline=True)
        self.assertEqual((r["level"], r["problems"][0]["kind"]), ("absent", "nolink"))
        b["nodes"]["/sound"]["dais"] += ["/audio-controller@2", "/hdmi@4"]
        self.assertEqual(judge_feature(f, b, drv, mainline=True)["level"], "described")


if __name__ == "__main__":
    unittest.main()
