import unittest

from sbcml.fingerprint import armbian_code, scan_code, source_tree


class Fingerprint(unittest.TestCase):
    def test_comments_and_docstrings_do_not_count(self):
        a = 'def f(x):\n    """Old words."""\n    return x + 1  # a note\n'
        b = 'def f(x):\n    """New, longer words."""\n    # another note\n    return x + 1\n'
        self.assertEqual(source_tree(a), source_tree(b))

    def test_code_does(self):
        self.assertNotEqual(source_tree("def f(x):\n    return x + 1\n"), source_tree("def f(x):\n    return x + 2\n"))

    def test_armbian_depends_on_scan(self):
        self.assertEqual(len(scan_code()), 16)
        self.assertNotEqual(scan_code(), armbian_code())
