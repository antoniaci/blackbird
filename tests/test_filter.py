import os
import sys
import unittest

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "src"))

from src.modules.utils.filter import evaluate_condition, filterAccounts


SITE = {"name": "GitHub", "cat": "coding", "e_code": 200}


class TestEvaluateCondition(unittest.TestCase):
    def test_equality_is_case_insensitive(self):
        self.assertTrue(evaluate_condition("name", "=", "github", SITE))
        self.assertFalse(evaluate_condition("name", "=", "gitlab", SITE))

    def test_contains_and_not_equal(self):
        self.assertTrue(evaluate_condition("name", "~", "hub", SITE))
        self.assertTrue(evaluate_condition("cat", "!=", "social", SITE))

    def test_numeric_comparisons(self):
        self.assertTrue(evaluate_condition("e_code", ">", "199", SITE))
        self.assertTrue(evaluate_condition("e_code", "<", "201", SITE))
        self.assertTrue(evaluate_condition("e_code", ">=", "200", SITE))
        self.assertTrue(evaluate_condition("e_code", "<=", "200", SITE))
        self.assertFalse(evaluate_condition("e_code", ">", "200", SITE))

    def test_numeric_comparison_on_non_numeric_value_does_not_crash(self):
        self.assertFalse(evaluate_condition("name", ">", "5", SITE))
        self.assertFalse(evaluate_condition("e_code", "<", "abc", SITE))

    def test_missing_property_does_not_match(self):
        self.assertFalse(evaluate_condition("missing", "=", "x", SITE))


class TestFilterAccounts(unittest.TestCase):
    def test_logical_operators(self):
        self.assertTrue(filterAccounts("cat=coding and e_code>=200", SITE))
        self.assertFalse(filterAccounts("cat=social and e_code>=200", SITE))
        self.assertTrue(filterAccounts("cat=social or name=github", SITE))

    def test_non_numeric_comparison_in_compound_filter(self):
        self.assertTrue(filterAccounts("name>5 or cat=coding", SITE))


if __name__ == "__main__":
    unittest.main()
