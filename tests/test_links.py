import shutil
import subprocess
import unittest

from sbcml.derive import tree_links

DTS = """/dts-v1/;
/ {
    smmu: iommu@1 { compatible = "x,smmu"; #iommu-cells = <1>; };
    dp: dpaux@2 { compatible = "x,dpaux"; #phy-cells = <0>; };
    usbphy: phy@3 { compatible = "x,usb-phy"; #phy-cells = <1>; };
    mmc@4 { compatible = "x,sdhci"; iommus = <&smmu 2>; };
    usb@5 { compatible = "x,dwc3"; phys = <&usbphy 3>, <&dp>; };
};
"""


@unittest.skipUnless(shutil.which("dtc"), "needs dtc")
class PhandleArguments(unittest.TestCase):
    def test_an_argument_is_not_a_phandle(self):
        blob = subprocess.run(["dtc", "-q", "-@", "-I", "dts", "-O", "dtb"], input=DTS.encode(),
                              capture_output=True, check=True).stdout
        nodes = tree_links(blob)["nodes"]
        # dtc numbers the phandles 1 to 3, so mmc's argument 2 and usb's
        # argument 3 are each some node's phandle, and are not links
        self.assertEqual(nodes["/mmc@4"]["phys"], ["/iommu@1"])
        self.assertEqual(nodes["/usb@5"]["phys"], ["/phy@3", "/dpaux@2"])
