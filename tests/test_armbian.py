import gzip
import tempfile
import unittest
from pathlib import Path

from sbcml.armbian import family_branches, kernel_versions

COMMON = """\
# shared include
case $BRANCH in

	current)
		declare -g KERNEL_MAJOR_MINOR="6.18"
		declare -g LINUXFAMILY=rockchip64
		;;

	edge)
		declare -g KERNEL_MAJOR_MINOR="7.0"    # comment after value
		declare -g LINUXFAMILY=rockchip64
		;;
esac

case $BOOT_SOC in
	rk3399)
		LINUXFAMILY=not-a-branch-setting
		;;
esac
"""

FAMILY = """\
source "${BASH_SOURCE%/*}/include/common.inc"

case $BRANCH in
	vendor)
		declare -g KERNEL_MAJOR_MINOR="6.1"
		case $BOARD in
			x) LINUXFAMILY=nested-ignored ;;
		esac
		;;
	legacy | oldlts)
		declare -g KERNEL_MAJOR_MINOR="5.10"
		LINUXFAMILY=rk35xx
		;;
esac
"""


class FamilyBranches(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        fams = Path(self.tmp.name) / "config/sources/families"
        (fams / "include").mkdir(parents=True)
        (fams / "include/common.inc").write_text(COMMON)
        (fams / "myfam.conf").write_text(FAMILY)
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_include_then_own_blocks(self):
        b = family_branches(self.root, "myfam")
        self.assertEqual(b["current"], {"KERNEL_MAJOR_MINOR": "6.18", "LINUXFAMILY": "rockchip64"})
        self.assertEqual(b["edge"]["KERNEL_MAJOR_MINOR"], "7.0")

    def test_default_linuxfamily_is_boardfamily_and_nested_case_ignored(self):
        self.assertEqual(family_branches(self.root, "myfam")["vendor"],
                         {"KERNEL_MAJOR_MINOR": "6.1", "LINUXFAMILY": "myfam"})

    def test_multi_label(self):
        b = family_branches(self.root, "myfam")
        self.assertEqual(b["legacy"], b["oldlts"])
        self.assertEqual(b["oldlts"]["LINUXFAMILY"], "rk35xx")

    def test_non_branch_case_ignored(self):
        self.assertNotIn("rk3399", family_branches(self.root, "myfam"))

    def test_unknown_family(self):
        self.assertEqual(family_branches(self.root, "nope"), {})


class AptIndex(unittest.TestCase):
    def test_newest_version_and_kernel_from_filename(self):
        stanzas = [
            ("linux-image-edge-rockchip64", "26.8.14", "linux-image-edge-rockchip64_26.8.14_arm64__7.3.1-S79a9-R448a.deb"),
            ("linux-image-edge-rockchip64", "26.11.4", "linux-image-edge-rockchip64_26.11.4_arm64__7.3.6-S1a03-R448a.deb"),
            ("linux-image-edge-rockchip64", "26.2.1", "linux-image-edge-rockchip64_26.2.1_arm64__6.19.0-S05f7-R448a.deb"),
            ("linux-image-edge-meson64", "25.11.2", "linux-image-edge-meson64_25.11.2_arm64__6.18-rc6-S6a23-R448a.deb"),
            ("armbian-bsp-cli-x-edge", "26.11.4", "armbian-bsp-cli-x-edge_26.11.4_arm64__1-PC61c5.deb"),
        ]
        text = "\n\n".join(f"Package: {p}\nVersion: {v}\nFilename: pool/main/l/x/{f}" for p, v, f in stanzas)
        with tempfile.TemporaryDirectory() as td:
            idx = Path(td) / "Packages.gz"
            idx.write_bytes(gzip.compress(text.encode()))
            kv = kernel_versions(idx)
        self.assertEqual(kv["linux-image-edge-rockchip64"], {"armbian": "26.11.4", "kernel": "7.3.6"})
        self.assertEqual(kv["linux-image-edge-meson64"]["kernel"], "6.18-rc6")
        self.assertNotIn("armbian-bsp-cli-x-edge", kv)


if __name__ == "__main__":
    unittest.main()
