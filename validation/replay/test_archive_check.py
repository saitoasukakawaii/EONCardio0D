import unittest
from archive_check import SNAPSHOT, accept, compare, current, record


class Archive(unittest.TestCase):
    def setUp(self):
        self.good = record("paper", "a", "peak", 2, 0, 5)
        self.bad = record("paper", "b", "peak", 6, 0, 5)
        self.rows = [self.good, self.bad]

    def test_snapshot(self):
        counts = compare(accept.rows(SNAPSHOT), current())
        self.assertEqual(sum(counts.values()), 393)
        self.assertEqual(counts["numerical", "PASS"], 68)
        self.assertEqual(counts["paper", "FAIL"], 20)
        self.assertEqual(sum(v for (s, k), v in counts.items() if k == "FAIL"), 112)

    def test_identity_not_count(self):
        compare(self.rows, self.rows[::-1])
        for rows in ([self.good], self.rows+[self.bad], [],
                     [dict(self.good, case="b"), dict(self.bad, case="a")]):
            with self.assertRaises(ValueError):
                compare(self.rows, rows)

    def test_changed_limits_values_or_verdicts(self):
        for changes in (dict(upper=5.5), dict(value=7), dict(value=float("nan")),
                        dict(status="PASS"), dict(value=3, status="PASS")):
            with self.assertRaises(ValueError):
                compare(self.rows, [self.good, dict(self.bad, **changes)])

    def test_numerical_failure_never_archivable(self):
        failed = [dict(self.bad, scope="numerical")]
        with self.assertRaises(ValueError):
            compare(failed, failed)


if __name__ == "__main__":
    unittest.main()
