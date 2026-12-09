import unittest

from sbcml.judge import judge_feature, since
from sbcml.match import match_boards

DRV = {"rockchip,rk3576-vop": ["x.c"], "rockchip,rk3576-dp": ["dp.c"], "rockchip,rk3576-usbdp-phy": ["p.c"]}


def board(**status):
    labels, nodes = {}, {}
    compat = {"vop": "rockchip,rk3576-vop", "dp": "rockchip,rk3576-dp", "usbdp_phy": "rockchip,rk3576-usbdp-phy",
              "edp": "rockchip,rk3576-edp"}
    for label, st in status.items():
        path = f"/soc/{label}@0"
        labels[label] = path
        nodes[path] = {"compatible": [compat[label]], "status": st}
    return {"labels": labels, "nodes": nodes, "root_compatible": []}


DP = {"id": "dp", "requires": ["dp", "vop", "usbdp_phy"]}


class JudgeRules(unittest.TestCase):
    def test_shared_nodes_enabled_but_primary_disabled_is_disabled(self):
        # vop and usbdp_phy are on for HDMI/USB; that must not make DP "partial".
        b = board(dp="disabled", vop="okay", usbdp_phy="okay")
        self.assertEqual(judge_feature(DP, b, DRV)["level"], "disabled")

    def test_all_on_with_drivers_is_described(self):
        b = board(dp="okay", vop="okay", usbdp_phy="okay")
        self.assertEqual(judge_feature(DP, b, DRV)["level"], "described")

    def test_primary_on_but_phy_off_is_partial(self):
        b = board(dp="okay", vop="okay", usbdp_phy="disabled")
        r = judge_feature(DP, b, DRV)
        self.assertEqual(r["level"], "partial")
        self.assertIn({"kind": "disabled", "node": "usbdp_phy"}, r["problems"])

    def test_no_driver_is_partial(self):
        b = board(edp="okay", vop="okay")
        r = judge_feature({"id": "edp", "requires": ["edp", "vop"]}, b, DRV)
        self.assertEqual(r["level"], "partial")

    def test_missing_primary_is_absent(self):
        b = board(vop="okay")
        self.assertEqual(judge_feature(DP, b, DRV)["level"], "absent")

    def test_since_requires_staying_described(self):
        tags = ["v1.0", "v1.1", "v1.2", "v1.3"]
        cells = {"v1.0": {"level": "described"}, "v1.1": {"level": "partial"},
                 "v1.2": {"level": "described"}, "v1.3": {"level": "described"}}
        self.assertEqual(since(cells, tags), "v1.2")


def inv(board_id, fdt, vendor="armsom", name=None):
    return {board_id: {"BOARD": board_id, "BOARD_SUPPORT_LEVEL": "conf", "BOARD_POSSIBLE_BRANCHES": ["edge"],
                       "BOARD_FILE_HARDWARE_DESC": "RK3576",
                       "BOARD_TOP_LEVEL_VARS": {"BOOT_FDT_FILE": fdt, "BOARD_VENDOR": vendor,
                                                "BOARD_NAME": name or board_id}}}


MAINLINE = {"rockchip/rk3576-armsom-cm5-io.dts": ["armsom,cm5-io", "armsom,cm5", "rockchip,rk3576"],
            "rockchip/rk3576-rock-4d.dts": ["radxa,rock-4d", "rockchip,rk3576"]}


class MatchRules(unittest.TestCase):
    def test_media_suffix(self):
        r = match_boards(inv("radxa-rock-4d", "rockchip/rk3576-rock-4d-spi.dtb", "radxa"), MAINLINE, {}, ["rk3576"])
        self.assertEqual((r["radxa-rock-4d"]["tier"], r["radxa-rock-4d"]["dts"]), ("1s", "rockchip/rk3576-rock-4d.dts"))

    def test_named_but_missing_dtb_is_not_fuzzy_matched(self):
        # Same SoM on another carrier: must not be linked to cm5-io.
        r = match_boards(inv("armsom-cm5-rpi-cm4-io", "rockchip/rk3576-armsom-cm5-rpi-cm4-io.dtb"), MAINLINE, {}, ["rk3576"])
        self.assertIsNone(r["armsom-cm5-rpi-cm4-io"]["dts"])

    def test_trailing_comment_in_fdt_is_cut(self):
        ml = {"rockchip/rk3588-nanopc-t6.dts": [], "rockchip/rk3588-nanopc-t6-lts.dts": []}
        fdt = 'rockchip/rk3588-nanopc-t6-lts.dtb" # As opposed to "rockchip/rk3588-nanopc-t6.dtb'
        r = match_boards(inv("nanopct6-lts", fdt), ml, {}, ["rk3588"])
        self.assertEqual(r["nanopct6-lts"]["dts"], "rockchip/rk3588-nanopc-t6-lts.dts")

    def test_other_soc_prefix_same_family(self):
        ml = {"rockchip/rk3582-radxa-e52c.dts": ["radxa,e52c", "rockchip,rk3582"]}
        r = match_boards(inv("radxa-e52c", "rockchip/rk3588s-radxa-e52c.dtb", "radxa"), ml, {},
                         ["rk3582", "rk3588", "rk3588s"])
        self.assertEqual((r["radxa-e52c"]["tier"], r["radxa-e52c"]["dts"]), ("1p", "rockchip/rk3582-radxa-e52c.dts"))

    def test_override_wins(self):
        r = match_boards(inv("armsom-cm5-rpi-cm4-io", "x.dtb"), MAINLINE,
                         {"armsom-cm5-rpi-cm4-io": None}, ["rk3576"])
        self.assertEqual(r["armsom-cm5-rpi-cm4-io"]["tier"], "override")


if __name__ == "__main__":
    unittest.main()


class Describe(unittest.TestCase):
    def test_every_kind(self):
        from sbcml.judge import describe
        self.assertEqual(describe({"kind": "disabled", "node": "hdptxphy0"}, "en"), "hdptxphy0: not enabled")
        self.assertEqual(describe({"kind": "missing", "node": "combphy2"}, "zh"), "combphy2: 节点不存在")
        self.assertEqual(describe({"kind": "nodriver", "node": "vpu", "compatible": "rockchip,rk3568-vpu"}, "en"),
                         "vpu: no driver claims rockchip,rk3568-vpu")


class OtherLabels(unittest.TestCase):
    """Armbian's and vendor trees label nodes otherwise: found by mainline's path."""

    def test_found_at_mainline_path(self):
        from sbcml.judge import judge_feature
        board = {"labels": {"sata2": "/sata@fc800000", "combphy2_psq": "/phy@fe840000"},
                 "nodes": {"/sata@fc800000": {"compatible": ["rockchip,rk3568-dwc-ahci"], "status": "okay"},
                           "/phy@fe840000": {"compatible": ["rockchip,rk3568-naneng-combphy"], "status": "okay"}}}
        drivers = {"rockchip,rk3568-dwc-ahci": ["x.c"], "rockchip,rk3568-naneng-combphy": ["y.c"]}
        feat = {"id": "sata", "requires": ["sata2", "combphy2"]}
        self.assertEqual(judge_feature(feat, board, drivers)["level"], "partial")
        self.assertEqual(judge_feature(feat, board, drivers, {"combphy2": "/phy@fe840000"})["level"], "described")
        # a path this tree does not have stays missing
        self.assertEqual(judge_feature(feat, board, drivers, {"combphy2": "/phy@fe999999"})["level"], "partial")


class RtcAny(unittest.TestCase):
    def test_pmic_rtc_counts(self):
        from sbcml.judge import judge_feature
        feat = {"id": "rtc", "board_node": {"name_re": "^rtc@", "compatible_re": "^(rockchip,rk809|haoyu,hym8563)$", "match": "any"}}
        drivers = {"rockchip,rk809": ["rk8xx-i2c.c"]}
        pmic = {"labels": {}, "nodes": {"/i2c@fdd40000/pmic@20": {"compatible": ["rockchip,rk809"], "status": "okay"}}}
        self.assertEqual(judge_feature(feat, pmic, drivers)["level"], "described")
        other = {"labels": {}, "nodes": {"/i2c@fdd40000/pmic@20": {"compatible": ["rockchip,rk806"], "status": "okay"}}}
        self.assertEqual(judge_feature(feat, other, drivers)["level"], "absent")
        # the default still needs every pattern
        both = dict(feat, board_node={k: v for k, v in feat["board_node"].items() if k != "match"})
        self.assertEqual(judge_feature(both, pmic, drivers)["level"], "absent")


class CompileFailure(unittest.TestCase):
    def test_board_kept_from_previous_release(self):
        import gzip, json, tempfile
        from pathlib import Path
        from sbcml.fingerprint import scan_code
        from sbcml.judge import load_cache
        tree = {"model": "X", "root_compatible": ["v,x", "rockchip,rk3588"], "labels": {}, "nodes": {}}
        with tempfile.TemporaryDirectory() as td:
            for tag, boards, errors in [("v7.2", {"rockchip/x.dts": tree}, {}),
                                        ("v7.3", {}, {"rockchip/x.dts": "dtc: syntax error"})]:
                Path(td, f"{tag}.json.gz").write_bytes(gzip.compress(json.dumps(
                    {"tag": tag, "code": scan_code(), "boards": boards, "errors": errors, "drivers": {}}).encode()))
            tags, data = load_cache(Path(td))
        self.assertEqual(tags, ["v7.2", "v7.3"])
        self.assertEqual(data["v7.3"]["boards"]["rockchip/x.dts"]["carried_from"], "v7.2")


class UnitAddress(unittest.TestCase):
    def test_vendor_tree_hangs_the_node_elsewhere(self):
        # the vendor tree: /phy@2b020000 labelled mipidcphy0; mainline:
        # /soc/phy@2b020000 labelled mipidcphy
        from sbcml.judge import judge_feature
        board = {"labels": {"mipidcphy0": "/phy@2b020000"},
                 "nodes": {"/phy@2b020000": {"compatible": ["rockchip,rk3576-mipi-dcphy"], "status": "okay"}}}
        f = {"id": "dsi", "requires": ["mipidcphy"]}
        drivers = {"rockchip,rk3576-mipi-dcphy": "phy-rockchip-samsung-dcphy"}
        self.assertEqual(judge_feature(f, board, drivers, {"mipidcphy": "/soc/phy@2b020000"})["level"], "described")
        # two nodes of that name and address: not guessed
        board["nodes"]["/other/phy@2b020000"] = board["nodes"]["/phy@2b020000"]
        self.assertEqual(judge_feature(f, board, drivers, {"mipidcphy": "/soc/phy@2b020000"})["level"], "absent")


class NotCompatible(unittest.TestCase):
    def test_wake_alarm_is_not_an_rtc(self):
        from sbcml.judge import _judge_board_node
        spec = {"name_re": "^rtc@", "compatible_re": "^haoyu,hym8563$", "match": "any",
                "not_compatible": ["amlogic,meson-vrtc"]}
        vrtc = {"nodes": {"/soc/bus@ff800000/rtc@a8": {"compatible": ["amlogic,meson-vrtc"], "status": "okay"}}}
        drivers = {"amlogic,meson-vrtc": ["drivers/rtc/rtc-meson-vrtc.c"], "haoyu,hym8563": ["drivers/rtc/rtc-hym8563.c"]}
        self.assertEqual(_judge_board_node(spec, vrtc, drivers)["level"], "absent")
        both = {"nodes": {**vrtc["nodes"], "/soc/i2c@1000/rtc@51": {"compatible": ["haoyu,hym8563"], "status": "okay"}}}
        self.assertEqual(_judge_board_node(spec, both, drivers)["level"], "described")


class DisabledParent(unittest.TestCase):
    def test_node_under_a_disabled_node_is_off(self):
        board = {"labels": {"csi": "/bus/shim@1/bridge@2", "dphy": "/bus/phy@3"},
                 "nodes": {"/bus": {"status": "okay", "compatible": ["simple-bus"]},
                           "/bus/shim@1": {"status": "disabled", "compatible": ["ti,j721e-csi2rx-shim"]},
                           "/bus/shim@1/bridge@2": {"status": "okay", "compatible": ["cdns,csi2rx"]},
                           "/bus/phy@3": {"status": "disabled", "compatible": ["cdns,dphy-rx"]}}}
        drivers = {"cdns,csi2rx": ["x.c"], "cdns,dphy-rx": ["y.c"], "ti,j721e-csi2rx-shim": ["z.c"]}
        r = judge_feature({"id": "camera", "requires": ["csi", "dphy"]}, board, drivers)
        self.assertEqual(r["level"], "disabled")  # not partial: the bridge is never created
        board["nodes"]["/bus/shim@1"]["status"] = "okay"
        self.assertEqual(judge_feature({"id": "camera", "requires": ["csi", "dphy"]}, board, drivers)["level"], "partial")


class NeverHad(unittest.TestCase):
    board = {"labels": {"xhci0": "/usb@1", "xhci1": "/usb@2", "combphy1": "/phy@4"},
             "nodes": {"/usb@1": {"status": "okay", "compatible": ["snps,dwc3"]},
                       "/usb@2": {"status": "disabled", "compatible": ["snps,dwc3"]},
                       "/phy@4": {"status": "okay", "compatible": ["rockchip,naneng-combphy"]}}}
    feat = {"id": "usb3", "any_of": [["xhci0", "combphy0"], ["xhci1", "combphy1"]]}
    drivers = {"snps,dwc3": ["a.c"], "rockchip,naneng-combphy": ["b.c"]}

    def test_a_part_the_board_never_had_is_not_partial(self):
        # RK3566: host0 is USB 2 only, there is no combphy0; host1 is off
        self.assertEqual(judge_feature(self.feat, self.board, self.drivers, mainline=True)["level"], "disabled")

    def test_another_tree_lacking_a_label_stays_partial(self):
        # Armbian's or OpenWrt's tree may label it otherwise
        self.assertEqual(judge_feature(self.feat, self.board, self.drivers)["level"], "partial")
        r = judge_feature(self.feat, self.board, self.drivers, paths={"combphy0": "/phy@3"})
        self.assertEqual(r["level"], "partial")
