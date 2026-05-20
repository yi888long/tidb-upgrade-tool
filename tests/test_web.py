import unittest

from upgrade_radar.web import analyze_payload, sample_payload


class WebPayloadTest(unittest.TestCase):
    def test_sample_payload_analyzes(self):
        result = analyze_payload(sample_payload())
        self.assertIn("report", result)
        self.assertIn("markdown", result)
        self.assertGreater(result["report"]["summary"]["total_findings"], 0)


if __name__ == "__main__":
    unittest.main()
