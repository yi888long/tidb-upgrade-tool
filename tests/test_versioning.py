import unittest

from upgrade_radar.versioning import Version, crossed, satisfies


class VersioningTest(unittest.TestCase):
    def test_parse_and_compare(self):
        self.assertLess(Version.parse("v6.5.1"), Version.parse("7.1.0"))
        self.assertEqual(str(Version.parse("7.1")), "v7.1.0")

    def test_satisfies_range(self):
        self.assertTrue(satisfies("v6.5.1", ">=6.5.0 <6.5.3"))
        self.assertFalse(satisfies("v6.5.3", ">=6.5.0 <6.5.3"))
        self.assertTrue(satisfies("v6.5.9", "6.5.x"))

    def test_crossed(self):
        self.assertTrue(crossed("v6.5.1", "v7.5.2", "v7.1.0"))
        self.assertFalse(crossed("v7.1.0", "v7.5.2", "v7.1.0"))


if __name__ == "__main__":
    unittest.main()

