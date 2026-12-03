import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sbcml import scan


class ForcedScan(unittest.TestCase):
    def test_every_vendor_stays_in_a_forced_scan(self):
        # each vendor is its own call into the same tag file; a forced scan
        # once wrote only the last vendor's boards (2026-12-03 full rescan)
        with tempfile.TemporaryDirectory() as d:
            repo, cache = Path(d) / "linux", Path(d) / "cache"
            dts = repo / "arch/arm64/boot/dts"
            tree = {"model": "M", "root_compatible": ["x,y"], "labels": {}, "nodes": {}}
            old = {"code": scan.scan_code(), "scopes": ["old:*"], "boards": {"old/gone.dts": {}}}
            cache.mkdir()
            (cache / "v1.0.json.gz").write_bytes(gzip.compress(json.dumps(old).encode()))
            with mock.patch.object(scan.K, "checkout"), \
                    mock.patch.object(scan, "board_dts_files", lambda r, v, s: [dts / v / f"{v}-board.dts"]), \
                    mock.patch.object(scan, "compile_dts", lambda r, p: tree), \
                    mock.patch.object(scan, "index_drivers", lambda r: {}), \
                    mock.patch.object(scan, "_STARTED_OVER", set()):
                for v in ("a", "b"):
                    scan.scan_tag(repo, "v1.0", v, ["*"], cache, force=True)
            got = json.loads(gzip.decompress((cache / "v1.0.json.gz").read_bytes()))
        self.assertEqual(sorted(got["boards"]), ["a/a-board.dts", "b/b-board.dts"])  # old cache gone, both kept
