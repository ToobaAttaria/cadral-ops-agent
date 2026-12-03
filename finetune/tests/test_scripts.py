import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from finetune.benchmark_api import (
    _classification_metrics,
    _parse_label,
    _price_from_env,
)
from finetune.compare import _read_results
from finetune.generate_dataset import (
    _stratified_split,
    _target_counts,
    _validate_example,
)


class DatasetTests(unittest.TestCase):
    def test_target_counts_and_stratified_split(self) -> None:
        counts = _target_counts(700)
        self.assertEqual(
            counts,
            {"support": 234, "orders": 233, "escalation": 233},
        )
        records = [
            {"text": f"{label} example {index}", "label": label}
            for label, count in counts.items()
            for index in range(count)
        ]

        train, test = _stratified_split(records, seed=42)
        train_again, test_again = _stratified_split(records, seed=42)

        self.assertEqual((len(train), len(test)), (560, 140))
        self.assertEqual(train, train_again)
        self.assertEqual(test, test_again)
        test_counts = Counter(record["label"] for record in test)
        for label, count in counts.items():
            self.assertLessEqual(abs(test_counts[label] - count * 0.2), 1)

    def test_rejects_personal_contact_details(self) -> None:
        self.assertIsNone(
            _validate_example(
                {
                    "message": "Please contact me at sample@example.co.uk about this order.",
                    "label": "orders",
                }
            )
        )
        self.assertIsNone(
            _validate_example(
                {
                    "message": "Please call +44 7700 900123 about my delayed delivery.",
                    "label": "orders",
                }
            )
        )


class BenchmarkTests(unittest.TestCase):
    def test_invalid_predictions_reduce_accuracy_and_recall(self) -> None:
        result = _classification_metrics(
            ["support", "orders", "escalation"],
            ["support", None, "orders"],
        )

        self.assertEqual(result["accuracy"], 1 / 3)
        self.assertEqual(result["invalid_predictions"], 1)
        self.assertEqual(result["per_class"]["orders"]["recall"], 0.0)
        self.assertEqual(result["per_class"]["escalation"]["recall"], 0.0)

    def test_label_parser_and_configurable_price(self) -> None:
        self.assertEqual(_parse_label("orders"), "orders")
        self.assertIsNone(_parse_label("I cannot classify this"))
        with patch.dict("os.environ", {"TEST_MODEL_PRICE": "0.25"}):
            self.assertEqual(_price_from_env("TEST_MODEL_PRICE", 0.0), 0.25)
        with patch.dict("os.environ", {"TEST_MODEL_PRICE": "-1"}):
            with self.assertRaises(ValueError):
                _price_from_env("TEST_MODEL_PRICE", 0.0)


class ComparisonTests(unittest.TestCase):
    def test_reads_single_and_multiple_model_results(self) -> None:
        models = [
            {"model": "base", "accuracy": 0.5},
            {"model": "fine-tuned", "accuracy": 0.8},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "colab.json"
            path.write_text(json.dumps(models), encoding="utf-8")

            self.assertEqual(_read_results(path), models)
            path.write_text(json.dumps(models[0]), encoding="utf-8")
            self.assertEqual(_read_results(path), [models[0]])


if __name__ == "__main__":
    unittest.main()
