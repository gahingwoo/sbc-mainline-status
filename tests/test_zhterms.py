import unittest

from sbcml.zhterms import name_words, senses, terms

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


if __name__ == "__main__":
    unittest.main()
