import tempfile
import unittest
from pathlib import Path

from sbcml import pagedates

PAGE = """<head><title>x</title></head><main id="m"><p class="{cls}">58 boards, mainline v7.4, updated {day}</p>
<p>58 块板子，主线 v7.4，{day} 更新</p><td>{built}</td><code>{commit}</code>
<p>Carried (now {kernel})</p><p><a href="x">socc</a> {socc} by reading the source, socc {socc}</p><script>{cls}</script><footer>{cls}</footer></main>"""
SAME = {"cls": "a", "day": "21 December 2026", "built": "2026-12-21T17:10:05+00:00",
        "commit": "c912c0c963de", "kernel": "6.18.68", "socc": "1.8.0"}


class PageDates(unittest.TestCase):
    def test_only_words_count(self):
        first = pagedates.content_hash(PAGE.format(**SAME))
        for change in ({"cls": "b"}, {"day": "22 December 2026"}, {"built": "2026-12-22T05:21:58Z"},
                       {"commit": "01a3736"}, {"socc": "1.9.0"}):
            self.assertEqual(pagedates.content_hash(PAGE.format(**{**SAME, **change})), first, change)
        self.assertNotEqual(pagedates.content_hash(PAGE.format(**{**SAME, "kernel": "6.18.69"})), first)

    def test_update_and_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / "site"
            for rel in (".", "zh", "board/x"):
                (site / rel).mkdir(parents=True, exist_ok=True)
                (site / rel / "index.html").write_text(PAGE.format(**SAME))
            dates = pagedates.update({"check": ["2026-12-01", "0"]}, site, "2026-12-21")
            self.assertEqual({rel: row[0] for rel, row in dates.items()},
                             {".": "2026-12-21", "zh": "2026-12-21", "board/x": "2026-12-21", "check": "2026-12-01"})
            (site / "board/x/index.html").write_text(PAGE.format(**{**SAME, "kernel": "6.18.69"}))
            later = pagedates.update(dates, site, "2026-12-22")
            self.assertEqual([rel for rel in later if later[rel] != dates[rel]], ["board/x"])
            self.assertEqual(pagedates.load(Path(tmp)), {})
            pagedates.save(Path(tmp), later)
            self.assertEqual(pagedates.load(Path(tmp)), later)


if __name__ == "__main__":
    unittest.main()
