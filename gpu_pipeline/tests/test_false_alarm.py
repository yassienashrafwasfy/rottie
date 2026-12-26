"""False-alarm arithmetic on made-up predictions."""

import unittest

from false_alarm_check import false_alarm_report, format_report, messages_needed, wilson


class FalseAlarmTest(unittest.TestCase):
    def test_messages_needed_is_the_smallest_sample(self):
        for rate in (0, 1, 2.5, 4):
            needed = messages_needed(rate)
            self.assertLess(wilson(rate * needed / 1000, needed)[1], .005)
            self.assertGreaterEqual(wilson(rate * (needed - 1) / 1000, needed - 1)[1], .005)
        # Wilson with no false alarm: n = z^2 (1 / 0.005 - 1).
        self.assertEqual(messages_needed(0), 765)
        self.assertIsNone(messages_needed(5))

    def test_reviews_are_counted_beside_flags(self):
        rows = [{"id": str(number)} for number in range(2000)]
        predictions = [{"id": row["id"], "verdict": "flag" if number < 4 else "review" if number < 14 else "allow"}
                       for number, row in enumerate(rows)]
        result = false_alarm_report(rows, predictions)
        self.assertEqual((result["false_flags"], result["reviews"]["count"], result["alerts"]["count"]), (4, 10, 14))
        self.assertEqual(result["reviews"]["per_1000"], 5.0)
        # Two per 1,000 passes the point estimate but the upper bound is over five.
        self.assertTrue(result["pass"])
        self.assertFalse(result["claim_under_limit"])
        text = "\n".join(format_report(result))
        self.assertIn("Reviews: 10 of 2000 = 5.00 per 1,000", text)
        self.assertIn("not supported", text)


if __name__ == "__main__":
    unittest.main()
