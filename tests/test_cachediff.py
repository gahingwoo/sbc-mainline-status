import gzip
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from sbcml.cachediff import changed


class CacheDiff(unittest.TestCase):
    def test_code_fingerprint_alone_is_no_difference(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            git = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)
            git("init", "-q")
            (r / "cache").mkdir()
            gz = lambda o: gzip.compress(json.dumps(o).encode(), mtime=0)
            (r / "cache/v1.json.gz").write_bytes(gz({"code": "a", "boards": {"x": 1}}))
            (r / "cache/v2.json.gz").write_bytes(gz({"code": "a", "boards": {"x": 1}}))
            (r / "cache/news.json").write_text('{"armbian": "1"}')
            git("add", ".")
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c")
            (r / "cache/v1.json.gz").write_bytes(gz({"code": "b", "boards": {"x": 1}}))  # new code only
            (r / "cache/v2.json.gz").write_bytes(gz({"code": "b", "boards": {"x": 2}}))  # really differs
            (r / "cache/news.json").write_text('{"armbian": "2"}')
            self.assertEqual(changed(r, ["cache/news.json"]), ["cache/v2.json.gz"])
