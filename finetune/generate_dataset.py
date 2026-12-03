"""Generate and stratify synthetic route-classification examples using the API LLM."""

import argparse
import json
import os
import random
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

from backend.llm.client import LLMClient, LLMClientError, LLMResponse


ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "finetune" / "data"
ALL_PATH = DATA_DIR / "all.jsonl"
TRAIN_PATH = DATA_DIR / "train.jsonl"
TEST_PATH = DATA_DIR / "test.jsonl"
LABELS = ("support", "orders", "escalation")
SEED = 42
BATCH_SIZE = 25
MAX_BATCH_ATTEMPTS = 5
SUCCESS_DELAY_SECONDS = 2
EMAIL_PATTERN = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
PHONE_PATTERN = re.compile(r"(?<!\w)(?:\+44|0)\s*(?:\d[\s().-]*){9,}(?!\w)")
JSON_DECODER = json.JSONDecoder()

LABEL_GUIDANCE = (
    "support: general policy, product, delivery-information, payment, promotion, "
    "or account questions; mild frustration alone stays support when no order action "
    "is requested. orders: a specific order's status/tracking, cancellation, change, "
    "or refund request. escalation: legal threats, chargebacks, fraud, safety risks, "
    "or severe abuse/high-risk distress. Borderline rule: an angry customer who only "
    "asks where an order is remains orders; an explicit legal/chargeback/safety threat "
    "is escalation even if phrased calmly."
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=int, default=700)
    parser.add_argument("--batch-size", type=int, default=BATCH_SIZE)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--delay-seconds", type=float, default=SUCCESS_DELAY_SECONDS)
    args = parser.parse_args()
    if args.target < len(LABELS) or args.batch_size < len(LABELS):
        raise ValueError("Target and batch size must allow examples from all three labels.")
    if args.delay_seconds < 0:
        raise ValueError("--delay-seconds cannot be negative.")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    records = _read_jsonl(ALL_PATH)
    records = _deduplicate_records(records)
    _write_jsonl_atomic(ALL_PATH, records)
    if len(records) > args.target:
        raise ValueError(
            f"{ALL_PATH} already has {len(records)} examples, above target {args.target}."
        )

    targets = _target_counts(args.target)
    current = Counter(record["label"] for record in records)
    if any(current[label] > targets[label] for label in LABELS):
        raise ValueError("Existing examples exceed the balanced target for a label.")

    client = LLMClient()
    seen = {_normalise(record["text"]) for record in records}
    batch_number = 0
    while len(records) < args.target:
        current = Counter(record["label"] for record in records)
        remaining_by_label = {
            label: targets[label] - current[label] for label in LABELS
        }
        quotas = _next_quotas(remaining_by_label, args.batch_size)
        accepted = _generate_batch(
            client=client,
            quotas=quotas,
            batch_number=batch_number,
            seen=seen,
        )
        records.extend(accepted)
        seen.update(_normalise(record["text"]) for record in accepted)
        _write_jsonl_atomic(ALL_PATH, records)
        batch_number += 1
        counts = Counter(record["label"] for record in records)
        print(
            f"Saved {len(records)}/{args.target} examples; "
            f"labels={dict(counts)}; batch={batch_number}."
        )
        if len(records) < args.target and args.delay_seconds:
            time.sleep(args.delay_seconds)

    train, test = _stratified_split(records, seed=args.seed)
    _write_jsonl_atomic(TRAIN_PATH, train)
    _write_jsonl_atomic(TEST_PATH, test)
    print(
        f"Complete: {len(records)} total, {len(train)} train, {len(test)} test; "
        f"labels={dict(Counter(record['label'] for record in records))}."
    )


def _generate_batch(
    *,
    client: LLMClient,
    quotas: dict[str, int],
    batch_number: int,
    seen: set[str],
) -> list[dict[str, str]]:
    remaining = dict(quotas)
    accepted: list[dict[str, str]] = []
    batch_seen: set[str] = set()
    for attempt in range(1, MAX_BATCH_ATTEMPTS + 1):
        if sum(remaining.values()) == 0:
            return accepted
        messages = _generation_messages(
            quotas=remaining,
            batch_number=batch_number,
            attempt=attempt,
        )
        try:
            response = _generate_with_retries(client, messages)
            generated = _parse_examples(response.text)
        except (ValueError, json.JSONDecodeError):
            generated = []
        needed = dict(remaining)
        for item in generated:
            record = _validate_example(item)
            if record is None or needed.get(record["label"], 0) <= 0:
                continue
            normalized = _normalise(record["text"])
            if normalized in seen or normalized in batch_seen:
                continue
            accepted.append(record)
            batch_seen.add(normalized)
            needed[record["label"]] -= 1
        remaining = needed
        if sum(remaining.values()):
            print(
                f"Batch {batch_number + 1}: retrying for "
                f"{sum(remaining.values())} missing unique examples "
                f"(attempt {attempt}/{MAX_BATCH_ATTEMPTS})."
            )
            if attempt < MAX_BATCH_ATTEMPTS:
                time.sleep(min(2**attempt, 10))
    if sum(remaining.values()):
        raise RuntimeError(
            f"Could not complete batch {batch_number + 1}; remaining label counts: "
            f"{remaining}. Existing batches are saved and can be resumed."
        )
    return accepted


def _generate_with_retries(
    client: LLMClient,
    messages: list[dict[str, str]],
) -> LLMResponse:
    max_retries = 2
    for attempt in range(max_retries + 1):
        try:
            return client.generate(messages, temperature=0.7, max_tokens=4096)
        except LLMClientError as error:
            retryable = "failed after" in str(error).casefold()
            if not retryable or attempt == max_retries:
                raise
            delay = min(15 * (2**attempt), 120)
            print(
                f"Provider temporarily unavailable; retry "
                f"{attempt + 1}/{max_retries} after {delay} seconds."
            )
            time.sleep(delay)
    raise RuntimeError("Dataset generation exhausted its retry loop.")


def _generation_messages(
    *,
    quotas: dict[str, int],
    batch_number: int,
    attempt: int,
) -> list[dict[str, str]]:
    tones = (
        "polite and concise",
        "impatient, with a small typo",
        "calm but detailed",
        "informal British English",
        "frustrated but not necessarily high-risk",
        "confused, with a follow-up question",
        "very short, conversational",
        "longer and specific",
    )
    tone = tones[(batch_number + attempt - 1) % len(tones)]
    count_text = json.dumps(quotas, sort_keys=True)
    return [
        {
            "role": "system",
            "content": (
                "Create synthetic UK e-commerce customer messages for a three-way "
                "intent classifier. Return only a valid JSON array of objects, each "
                'with exactly the keys "message" and "label". Labels must be exactly '
                "support, orders, or escalation. Each message must sound like a "
                "customer, not an assistant. Do not write answers or explanations. "
                "Use fictional/generic details only: no real names, email addresses, "
                "phone numbers, street addresses, postcodes, payment data, or actual "
                "customer data. Use varied topics, lengths, punctuation, typos, and "
                f"tones. Label guidance: {LABEL_GUIDANCE}"
            ),
        },
        {
            "role": "user",
            "content": (
                f"Generate exactly {sum(quotas.values())} unique messages with these "
                f"exact label counts: {count_text}. For this batch, use a {tone} tone "
                "mix while keeping substantial variety. Include several tricky "
                "borderline examples, especially angry customers who only ask for "
                "order status (label orders), and calm but explicit legal, safety, "
                "fraud, or chargeback concerns (label escalation). Avoid repetitive "
                "templates and do not include extra keys or markdown."
            ),
        },
    ]


def _parse_examples(text: str) -> list[dict[str, Any]]:
    for index, character in enumerate(text):
        if character not in "[{":
            continue
        try:
            parsed, _ = JSON_DECODER.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            parsed = parsed.get("examples", parsed.get("messages"))
        if isinstance(parsed, list):
            return [item for item in parsed if isinstance(item, dict)]
    raise ValueError("Provider response did not contain a JSON array.")


def _validate_example(item: dict[str, Any]) -> dict[str, str] | None:
    text = item.get("message", item.get("text"))
    label = item.get("label")
    if not isinstance(text, str) or not isinstance(label, str):
        return None
    text = " ".join(text.split())
    label = label.strip().casefold()
    if not 12 <= len(text) <= 600 or label not in LABELS:
        return None
    if EMAIL_PATTERN.search(text) or PHONE_PATTERN.search(text):
        return None
    return {"text": text, "label": label}


def _read_jsonl(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    records = []
    with path.open(encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON at {path}:{line_number}.") from error
            normalized = _validate_example(record) if isinstance(record, dict) else None
            if normalized is None:
                raise ValueError(f"Invalid dataset record at {path}:{line_number}.")
            records.append(normalized)
    return records


def _deduplicate_records(records: list[dict[str, str]]) -> list[dict[str, str]]:
    unique = []
    seen: set[str] = set()
    for record in records:
        key = _normalise(record["text"])
        if key not in seen:
            unique.append(record)
            seen.add(key)
    return unique


def _normalise(text: str) -> str:
    return re.sub(r"\W+", " ", text.casefold(), flags=re.UNICODE).strip()


def _target_counts(target: int) -> dict[str, int]:
    base, extra = divmod(target, len(LABELS))
    return {label: base + (index < extra) for index, label in enumerate(LABELS)}


def _next_quotas(remaining: dict[str, int], batch_size: int) -> dict[str, int]:
    total_remaining = sum(remaining.values())
    size = min(batch_size, total_remaining)
    exact = {
        label: size * remaining[label] / total_remaining
        for label in LABELS
    }
    quotas = {label: min(remaining[label], int(exact[label])) for label in LABELS}
    slots = size - sum(quotas.values())
    order = sorted(
        LABELS,
        key=lambda label: (-(exact[label] - int(exact[label])), LABELS.index(label)),
    )
    for label in order:
        if slots == 0:
            break
        if quotas[label] < remaining[label]:
            quotas[label] += 1
            slots -= 1
    return quotas


def _stratified_split(
    records: list[dict[str, str]],
    *,
    seed: int,
    train_fraction: float = 0.8,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    rng = random.Random(seed)
    groups = {
        label: [record for record in records if record["label"] == label]
        for label in LABELS
    }
    total_train = round(len(records) * train_fraction)
    exact_train = {
        label: len(groups[label]) * train_fraction for label in LABELS
    }
    train_counts = {label: int(exact_train[label]) for label in LABELS}
    slots = total_train - sum(train_counts.values())
    order = sorted(
        LABELS,
        key=lambda label: (
            -(exact_train[label] - int(exact_train[label])),
            LABELS.index(label),
        ),
    )
    for label in order[:slots]:
        train_counts[label] += 1

    train: list[dict[str, str]] = []
    test: list[dict[str, str]] = []
    for label in LABELS:
        rng.shuffle(groups[label])
        split_at = train_counts[label]
        train.extend(groups[label][:split_at])
        test.extend(groups[label][split_at:])
    rng.shuffle(train)
    rng.shuffle(test)
    return train, test


def _write_jsonl_atomic(path: Path, records: list[dict[str, str]]) -> None:
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    with temporary_path.open("w", encoding="utf-8", newline="\n") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
        file.flush()
        os.fsync(file.fileno())
    os.replace(temporary_path, path)


if __name__ == "__main__":
    main()
