import tempfile
import unittest
from pathlib import Path

from sbcml.armbian import default_overlays

FAMILY = """
function write_unit() {
	cat <<- EOT > "${MOUNT}"/etc/systemd/system/x.service
	[Install]
	dtoverlay=not-this
	EOT
}
function write_config() {
	cat <<- EOD > "${MOUNT}"/boot/firmware/config.txt
		dtparam=audio=on
		dtoverlay=vc4-kms-v3d
		[cm5]
		dtoverlay=dwc2,dr_mode=host
		dtoverlay=cm5-only
		[all]
		dtoverlay=everywhere
	EOD
}
"""


class Overlays(unittest.TestCase):
    def test_config_txt_overlays_for_every_model(self):
        with tempfile.TemporaryDirectory() as td:
            fam = Path(td) / "config/sources/families"
            fam.mkdir(parents=True)
            (fam / "bcm2711.conf").write_text(FAMILY)
            self.assertEqual(default_overlays(Path(td), "bcm2711"), ["vc4-kms-v3d", "everywhere"])
            self.assertEqual(default_overlays(Path(td), "none"), [])
