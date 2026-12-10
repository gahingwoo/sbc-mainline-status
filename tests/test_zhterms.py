import unittest

import tempfile
from pathlib import Path

from sbcml.zhterms import hand, merged, name_words, senses, terms

LINES = [
    "香橙 香橙 [xiang1 cheng2] /orange (tree and fruit)/",
    "派 派 [pai4] /clique; school/(loanword) pi (Greek letter Π, π); the circular ratio/(loanword) pie/",
    "泰山 泰山 [Tai4 shan1] /Mt Tai in Shandong/",
    "貓 猫 [mao1] /cat (CL:隻|只[zhi1])/",
    "於 于 [yu2] /in; at; to; from; by/",
    "皮 皮 [pi2] /leather; skin/",
    "# comment",
]


class ZhTerms(unittest.TestCase):
    def test_words(self):
        self.assertEqual(name_words(["EmbedFire LubanCat 2", "LCKFB TaishanPi 3M"]),
                         {"embed", "fire", "luban", "cat", "lckfb", "taishan", "pi"})

    def test_senses(self):
        self.assertIn(("pi", True), senses("(loanword) pi (Greek letter Π, π); the circular ratio"))
        self.assertEqual(senses("cat (CL:隻|只[zhi1])"), [("cat", False)])

    def test_table(self):
        t = terms(LINES, {"orange", "pi", "taishan", "cat", "in", "to", "by"})
        self.assertEqual(t, {"香橙": ["orange"], "派": ["pi"], "泰山": ["taishan"], "猫": ["cat"]})

    def test_one_character_reading_not_used(self):
        # 皮 reads pi but is no loanword for it
        self.assertNotIn("皮", terms(LINES, {"pi"}))


class HandNames(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "zh-names.yaml"
            p.write_text(text)
            return hand(p)

    def test_needs_source(self):
        with self.assertRaises(ValueError):
            self.load("- {zh: 瑞芯微, words: [rockchip]}\n")

    def test_over_dictionary(self):
        names = self.load("- {zh: 香橙派, words: [xunlong, orange], source: 'https://example.org/'}\n")
        t = merged({"香橙": ["orange"], "派": ["pi"]}, names)
        self.assertEqual(t["香橙派"], ["xunlong", "orange"])
        self.assertEqual(t["派"], ["pi"])


if __name__ == "__main__":
    unittest.main()
