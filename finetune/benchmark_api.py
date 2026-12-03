"""Benchmark the configured Groq model on the held-out routing test set."""

import argparse
import json
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from backend.llm.client import LLMClient, LLMClientError, LLMResponse


ROOT_DIR = Path(__file__).resolve().parents[1]
TEST_PATH = ROOT_DIR / "finetune" / "data" / "test.jsonl"
RESULTS_PATH = ROOT_DIR / "finetune" / "results" / "api.json"
LABELS = ("support", "orders", "escalation")
DEFAULT_INPUT_PRICE_PER_MILLION_USD = 0.0
DEFAULT_OUTPUT_PRICE_PER_MILLION_USD = 0.0
LABEL_PATTERN = re.compile(r"\b(support|orders|escalation)\b", re.IGNORECASE)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay-seconds", type=float, default=1.0)
    args = parser.parse_args()
    if args.delay_seconds < 0:
        raise ValueError("--delay-seconds cannot be negative.")
    load_dotenv(ROOT_DIR / ".env")
    records = _read_test_data(TEST_PATH)
    client = LLMClient(provider="groq")
    input_price = _price_from_env(
        "GROQ_INPUT_PRICE_PER_MILLION_USD",
        DEFAULT_INPUT_PRICE_PER_MILLION_USD,
    )
    output_price = _price_from_env(
        "GROQ_OUTPUT_PRICE_PER_MILLION_USD",
        DEFAULT_OUTPUT_PRICE_PER_MILLION_USD,
    )

    predictions: list[str | None] = []
    latencies: list[int] = []
    prompt_tokens = 0
    completion_tokens = 0
    for index, record in enumerate(records, start=1):
        started_at = time.perf_counter()
        response = _generate_with_retries(client, record["text"], index)
        latencies.append(round((time.perf_counter() - started_at) * 1000))
        if response.tokens.prompt_tokens is None or response.tokens.completion_tokens is None:
            raise RuntimeError(
                f"Provider omitted token usage at test example {index}; "
                "cannot calculate cost."
            )
        prompt_tokens += response.tokens.prompt_tokens
        completion_tokens += response.tokens.completion_tokens
        predictions.append(_parse_label(response.text))
        if index % 10 == 0 or index == len(records):
            print(f"Benchmarked {index}/{len(records)} examples.")
        if args.delay_seconds and index < len(records):
            time.sleep(args.delay_seconds)

    truth = [record["label"] for record in records]
    metrics = _classification_metrics(truth, predictions)
    average_prompt_tokens = prompt_tokens / len(records)
    average_completion_tokens = completion_tokens / len(records)
    cost_per_1000 = (
        average_prompt_tokens * input_price
        + average_completion_tokens * output_price
    ) * 1000 / 1_000_000
    result: dict[str, Any] = {
        "model": client.model,
        "provider": client.provider,
        "model_type": "api",
        "model_size": "Hosted API (size not disclosed)",
        "sample_count": len(records),
        "accuracy": metrics["accuracy"],
        "per_class": metrics["per_class"],
        "invalid_predictions": metrics["invalid_predictions"],
        "avg_latency_ms": sum(latencies) / len(latencies),
        "average_prompt_tokens": average_prompt_tokens,
        "average_completion_tokens": average_completion_tokens,
        "cost_per_1000_requests_usd": cost_per_1000,
        "input_price_per_million_usd": input_price,
        "output_price_per_million_usd": output_price,
        "cost_note": (
            "Free-tier API billing is estimated as $0. Set "
            "GROQ_INPUT_PRICE_PER_MILLION_USD and "
            "GROQ_OUTPUT_PRICE_PER_MILLION_USD for a paid-equivalent estimate."
        ),
        "measured_at": datetime.now(timezone.utc).isoformat(),
    }

    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"Accuracy: {metrics['accuracy']:.4f}; "
        f"average latency: {result['avg_latency_ms']:.1f} ms; "
        f"cost/1000: ${cost_per_1000:.6f}; saved {RESULTS_PATH}."
    )


def _read_test_data(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Test dataset not found: {path}")
    records: list[dict[str, str]] = []
    with path.open(encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON at {path}:{line_number}.") from error
            if (
                not isinstance(record, dict)
                or not isinstance(record.get("text"), str)
                or record.get("label") not in LABELS
            ):
                raise ValueError(f"Invalid test record at {path}:{line_number}.")
            records.append({"text": record["text"], "label": record["label"]})
    if not records:
        raise ValueError(f"Test dataset is empty: {path}")
    return records


def _generate_with_retries(
    client: LLMClient,
    text: str,
    index: int,
) -> LLMResponse:
    max_retries = 2
    messages = [
        {
            "role": "system",
            "content": (
                "Classify the customer message into exactly one label: support, orders, "
                "or escalation. General policy/product questions are support; specific "
                "order status, cancellation, change, or refund requests are orders. "
                "Escalate legal threats, chargebacks, fraud, safety risks, or severe "
                "abuse. Anger alone does not escalate a routine order-status request. "
                "Return only the one-word label; do not answer the customer."
            ),
        },
        {"role": "user", "content": text},
    ]
    for attempt in range(max_retries + 1):
        try:
            # gpt-oss-20b uses completion tokens for reasoning before emitting the label.
            return client.generate(messages, temperature=0.0, max_tokens=256)
        except LLMClientError as error:
            retryable = "failed after" in str(error).casefold()
            if not retryable or attempt == max_retries:
                raise
            delay = min(15 * (2**attempt), 120)
            print(
                f"Temporary Groq failure at example {index}; "
                f"retry {attempt + 1}/{max_retries} after {delay} seconds."
            )
            time.sleep(delay)
    raise RuntimeError("API benchmark exhausted its retry loop.")


def _parse_label(text: str) -> str | None:
    match = LABEL_PATTERN.search(text.strip())
    return match.group(1).casefold() if match else None


def _classification_metrics(
    truth: list[str],
    predictions: list[str | None],
) -> dict[str, Any]:
    correct = sum(actual == predicted for actual, predicted in zip(truth, predictions))
    per_class: dict[str, dict[str, float | int]] = {}
    invalid = sum(prediction is None for prediction in predictions)
    for label in LABELS:
        true_positive = sum(
            actual == label and predicted == label
            for actual, predicted in zip(truth, predictions)
        )
        false_positive = sum(
            actual != label and predicted == label
            for actual, predicted in zip(truth, predictions)
        )
        false_negative = sum(
            actual == label and predicted != label
            for actual, predicted in zip(truth, predictions)
        )
        support = sum(actual == label for actual in truth)
        per_class[label] = {
            "precision": (
                true_positive / (true_positive + false_positive)
                if true_positive + false_positive
                else 0.0
            ),
            "recall": true_positive / support if support else 0.0,
            "support": support,
        }
    return {
        "accuracy": correct / len(truth),
        "per_class": per_class,
        "invalid_predictions": invalid,
    }


def _price_from_env(name: str, default: float) -> float:
    raw_value = os.getenv(name)
    if raw_value is None or not raw_value.strip():
        return default
    try:
        value = float(raw_value)
    except ValueError as error:
        raise ValueError(f"{name} must be a non-negative number.") from error
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be a non-negative number.")
    return value


if __name__ == "__main__":
    main()
