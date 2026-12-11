import unittest

from sbcml.judge import judge_feature

DRV = {"snps,dwc3": ["x"], "rockchip,phy": ["x"], "pcie": ["x"]}


def board(xhci_phys, speed=None, pcie_phys=("/phy",)):
    n = {
        "/usb": {"compatible": ["snps,dwc3"], "status": "okay", "phys": list(xhci_phys)},
        "/u2phy": {"compatible": ["rockchip,phy"], "status": "okay"},
        "/phy": {"compatible": ["rockchip,phy"], "status": "okay"},
        "/pcie": {"compatible": ["pcie"], "status": "okay", "phys": list(pcie_phys)},
    }
    if speed:
        n["/usb"]["speed"] = speed
    return {"nodes": n, "labels": {"usb": "/usb", "u2phy": "/u2phy", "combphy": "/phy", "pcie": "/pcie"}, "wired": True}


USB3 = {"id": "usb3", "requires": ["usb", "combphy"]}
PCIE = {"id": "pcie", "requires": ["pcie", "combphy", "u2phy"]}


class Wiring(unittest.TestCase):
    def test_usb3_with_its_phy(self):
        self.assertEqual(judge_feature(USB3, board(["/u2phy", "/phy"]), DRV, mainline=True)["level"], "described")

    def test_phy_given_to_pcie_is_no_usb3(self):
        r = judge_feature(USB3, board(["/u2phy"]), DRV, mainline=True)
        self.assertEqual(r["level"], "absent")
        self.assertEqual(r["problems"][0]["kind"], "elsewhere")

    def test_held_to_usb2(self):
        r = judge_feature(USB3, board(["/u2phy", "/phy"], speed="high-speed"), DRV, mainline=True)
        self.assertEqual((r["level"], r["problems"][0]["kind"]), ("absent", "usb2only"))

    def test_unused_phy_is_not_needed_elsewhere(self):
        # PCIe uses /phy only; /u2phy is the USB controller's: not PCIe's need
        self.assertEqual(judge_feature(PCIE, board(["/u2phy", "/phy"]), DRV, mainline=True)["level"], "described")

    def test_unwired_trees_unchanged(self):
        b = board(["/u2phy"])
        del b["wired"]
        self.assertEqual(judge_feature(USB3, b, DRV, mainline=True)["level"], "described")


if __name__ == "__main__":
    unittest.main()
