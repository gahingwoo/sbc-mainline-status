import gzip
import io
import lzma
import tarfile
import tempfile
import unittest
from pathlib import Path

from sbcml.armbian_kernels import _built, _deb_data, packages_index


def ar_member(name: str, body: bytes) -> bytes:
    head = f"{name + '/':<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(body):<10}`\n".encode()
    return head + body + (b"\n" if len(body) % 2 else b"")


def tar_xz(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return lzma.compress(buf.getvalue())


def deb(files: dict[str, bytes]) -> bytes:
    return (b"!<arch>\n" + ar_member("debian-binary", b"2.0\n")
            + ar_member("control.tar.xz", lzma.compress(b"")) + ar_member("data.tar.xz", tar_xz(files)))


class Deb(unittest.TestCase):
    def test_reads_data_tar_and_driver_index(self):
        files = {
            "./lib/modules/7.3.6/modules.alias": b"alias of:N*T*Crockchip,rk3588-vopC* rockchipdrm\n"
                                                 b"alias of:N*T*Crockchip,rk3588-vop rockchipdrm\n",
            "./lib/modules/7.3.6/modules.builtin.modinfo": b"snd_soc_rockchip_sai.alias=of:N*T*Crockchip,rk3576-sai\0",
            "./boot/config-7.3.6-edge-rockchip64": b"CONFIG_PCIE_ROCKCHIP_DW=y\n# CONFIG_RTC_DRV_ISL1208 is not set\n",
        }
        idx, cfg = _built(_deb_data(deb(files)))
        self.assertEqual(idx["rockchip,rk3588-vop"], "rockchipdrm")
        self.assertEqual(idx["rockchip,rk3576-sai"], "builtin:snd_soc_rockchip_sai")
        self.assertEqual(cfg, {"PCIE_ROCKCHIP_DW": "y"})

    def test_not_a_deb(self):
        with self.assertRaises(ValueError):
            _deb_data(b"PK\x03\x04")


class Packages(unittest.TestCase):
    def test_newest_image_and_dtb(self):
        text = "\n\n".join([
            "Package: linux-image-edge-rockchip64\nVersion: 26.8.14\nFilename: pool/a/old.deb",
            "Package: linux-image-edge-rockchip64\nVersion: 26.11.4\nFilename: pool/a/new.deb",
            "Package: linux-dtb-edge-rockchip64\nVersion: 26.11.4\nFilename: pool/a/dtb.deb",
            "Package: armbian-bsp-cli-x\nVersion: 26.11.4\nFilename: pool/a/bsp.deb",
        ])
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "Packages.gz"
            p.write_bytes(gzip.compress(text.encode()))
            idx = packages_index(p)
        self.assertEqual(idx["linux-image-edge-rockchip64"]["filename"], "pool/a/new.deb")
        self.assertIn("linux-dtb-edge-rockchip64", idx)
        self.assertNotIn("armbian-bsp-cli-x", idx)


if __name__ == "__main__":
    unittest.main()


class Image(unittest.TestCase):
    """Built-in drivers keep their of_device_id tables in the kernel image."""

    def table(self, *compats: str) -> bytes:
        # struct of_device_id: name[32], type[32], compatible[128], data
        return b"".join(b"\0" * 64 + c.encode().ljust(128, b"\0") + b"\0" * 8 for c in compats)

    def test_plain_gzip_and_zboot(self):
        from sbcml.armbian_kernels import _image, in_image
        raw = b"\0" * 56 + b"ARM\x64" + self.table("rockchip,rk3588-pcie", "rockchip,rk3588-dw-hdmi") + b"code"
        zboot = b"MZ\0\0zimg" + (64).to_bytes(4, "little")
        payload = gzip.compress(raw)
        zboot += len(payload).to_bytes(4, "little")
        zboot = zboot.ljust(64, b"\0") + payload
        for name, blob in [("./boot/vmlinuz-6.1", raw), ("./boot/vmlinuz-6.1", gzip.compress(raw)), ("./boot/vmlinuz-7.3", zboot)]:
            img = _image(_deb_data(deb({name: blob})))
            self.assertTrue(in_image(img, "rockchip,rk3588-pcie"))
            self.assertTrue(in_image(img, "rockchip,rk3588-dw-hdmi"))
            # a prefix of a longer string is not a match
            self.assertFalse(in_image(img, "rockchip,rk3588"))

    def test_no_image(self):
        from sbcml.armbian_kernels import _image
        self.assertIsNone(_image(_deb_data(deb({"./lib/modules/x/modules.alias": b""}))))

    def test_not_an_image(self):
        from sbcml.armbian_kernels import _image
        self.assertIsNone(_image(_deb_data(deb({"./boot/vmlinuz-x": b"\x28\xb5\x2f\xfd" + b"zstd data" * 20}))))
