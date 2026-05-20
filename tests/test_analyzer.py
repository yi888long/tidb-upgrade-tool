import unittest

from upgrade_radar.analyzer import analyze
from upgrade_radar.config_resolver import ClusterProfile, ParameterObservation
from upgrade_radar.knowledge import KnowledgeBase


class AnalyzerTest(unittest.TestCase):
    def test_explicit_value_overrides_target_default_change(self):
        kb = KnowledgeBase(
            config_parameters=[
                {
                    "name": "tidb_cost_model_version",
                    "component": "tidb",
                    "scope": "global_variable",
                    "defaults": [
                        {"version": "0.0.0", "value": "1"},
                        {"version": "7.1.0", "value": "2"},
                    ],
                    "risk_level": "high",
                    "impact_areas": ["planner"],
                }
            ],
            issues=[],
            behavior_changes=[],
        )
        profile = ClusterProfile(
            observations=[
                ParameterObservation(
                    component="tidb",
                    name="tidb_cost_model_version",
                    value="1",
                    source="persisted_variable",
                    explicit=True,
                )
            ]
        )
        report = analyze("v6.5.1", "v7.5.2", kb, profile)
        finding = report.config_findings[0]
        self.assertTrue(finding["is_explicitly_set"])
        self.assertEqual(finding["target_predicted_value"], "1")
        self.assertFalse(finding["behavior_changed"])
        self.assertEqual(finding["risk_level"], "medium")

    def test_unset_value_inherits_target_default_change(self):
        kb = KnowledgeBase(
            config_parameters=[
                {
                    "name": "tidb_cost_model_version",
                    "component": "tidb",
                    "scope": "global_variable",
                    "defaults": [
                        {"version": "0.0.0", "value": "1"},
                        {"version": "7.1.0", "value": "2"},
                    ],
                    "risk_level": "high",
                    "impact_areas": ["planner"],
                }
            ],
            issues=[],
            behavior_changes=[],
        )
        report = analyze("v6.5.1", "v7.5.2", kb, ClusterProfile())
        finding = report.config_findings[0]
        self.assertFalse(finding["is_explicitly_set"])
        self.assertEqual(finding["current_effective_value"], "1")
        self.assertEqual(finding["target_predicted_value"], "2")
        self.assertTrue(finding["behavior_changed"])
        self.assertEqual(finding["risk_level"], "high")


if __name__ == "__main__":
    unittest.main()

