import unittest

from sbcml.build import peripherals, releases


def node(compat, status="okay"):
    return {"compatible": [compat], "status": status}


class Peripherals(unittest.TestCase):
    def test_bus_children_and_driver_since(self):
        dts = "rockchip/b.dts"
        v1 = {"boards": {dts: {"nodes": {
            "/soc/i2c@1": node("rockchip,rk3588-i2c"),
            "/soc/i2c@1/rtc@51": node("haoyu,hym8563"),
            "/soc/i2c@1/usb-typec@22": node("fcs,fusb302", "disabled"),
            "/soc/i2c@1/usb-typec@22/connector": node("usb-c-connector"),
            "/soc/ethernet@2/mdio/ethernet-phy@1": node("ethernet-phy-id001c.c916"),
        }}}, "drivers": {"haoyu,hym8563": ["rtc.c"]}}
        v2 = {"boards": v1["boards"], "drivers": {"haoyu,hym8563": ["rtc.c"], "fcs,fusb302": ["tcpm.c"]}}
        got = {p["name"]: p for p in peripherals(dts, ["v1", "v2"], {"v1": v1, "v2": v2})}
        self.assertEqual(sorted(got), ["ethernet-phy@1", "rtc@51", "usb-typec@22"])  # not the connector
        self.assertEqual((got["rtc@51"]["match"], got["rtc@51"]["driver_since"]), ("driver", "v1"))
        self.assertEqual((got["usb-typec@22"]["driver_since"], got["usb-typec@22"]["enabled"]), ("v2", False))
        self.assertEqual(got["ethernet-phy@1"]["match"], "id")


class Releases(unittest.TestCase):
    def test_added_gained_lost(self):
        tags = ["v1", "v2", "v3"]
        boards = [
            {"id": "a", "first_tag": "v1", "features": {
                "hdmi": {"changes": [["v1", "disabled"], ["v2", "described"]]},
                "pcie": {"changes": [["v1", "described"], ["v3", "partial"]]}}},
            {"id": "b", "first_tag": "v3", "features": {"hdmi": {"changes": [["v3", "described"]]}}},
        ]
        r = {x["tag"]: x for x in releases(boards, tags)}
        self.assertEqual(list(r), ["v3", "v2", "v1"])
        self.assertEqual(r["v2"]["described"], [{"board": "a", "feature": "hdmi"}])
        self.assertEqual(r["v3"]["boards_added"], ["b"])
        self.assertEqual(r["v3"]["no_longer_described"], [{"board": "a", "feature": "pcie", "to": "partial"}])


if __name__ == "__main__":
    unittest.main()


class KernelCI(unittest.TestCase):
    def test_pairs_by_name_and_separators(self):
        from sbcml.kernelci import pair
        hw = [{"platform": "rk3568-rock3a", "boot_status_summary": {"PASS": 5, "FAIL": 1, "INCONCLUSIVE": 0}, "test_status_summary": {}},
              {"platform": "rk3588-rock-5b", "boot_status_summary": {"PASS": 9}, "test_status_summary": {"PASS": 3}},
              {"platform": "x86-something", "boot_status_summary": {"PASS": 1}}]
        out = pair(hw, ["rk3568-rock-3a", "rk3588-rock-5b", "rk3399-rock-pi-4b"])
        self.assertEqual(sorted(out), ["rk3568-rock-3a", "rk3588-rock-5b"])
        self.assertEqual(out["rk3568-rock-3a"]["boot"], {"PASS": 5, "FAIL": 1, "INCONCLUSIVE": 0})
        self.assertEqual(out["rk3588-rock-5b"]["platform"], "rk3588-rock-5b")
