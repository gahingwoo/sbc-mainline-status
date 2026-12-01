import unittest

from sbcml.render import T, email_off


class EmailOff(unittest.TestCase):
    def test_wraps_each_mailto_link_only(self):
        page = ('<a href="https://x">x</a> <a class="pf-v6-c-nav__link" href="mailto:a@b.c">'
                '<span>Contact</span></a> <address><a href="mailto:a@b.c">a@b.c</a></address>')
        out = email_off(page)
        self.assertEqual(out.count("<!--email_off-->"), 2)
        self.assertIn('<!--email_off--><a href="mailto:a@b.c">a@b.c</a><!--/email_off-->', out)
        self.assertIn('<a href="https://x">x</a> <!--email_off--><a class=', out)


class Strings(unittest.TestCase):
    def test_every_string_in_both_languages(self):
        self.assertEqual(sorted(set(T["en"]) ^ set(T["zh"])), [])


if __name__ == "__main__":
    unittest.main()
