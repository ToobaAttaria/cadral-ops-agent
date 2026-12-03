"""Export administrator-approved, de-identified feedback datasets."""

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from backend.db.database import SessionLocal
from backend.feedback.learning import (
    FEEDBACK_DATA_DIR,
    ROUTES,
    load_feedback_records,
    redact_personal_data,
)


def export_feedback_datasets(
    db: Session,
    *,
    output_dir: Path = FEEDBACK_DATA_DIR,
) -> tuple[int, int]:
    records = load_feedback_records(
        db,
        actions=("approved", "edited", "rejected"),
        eligible_only=True,
        successful_trace_only=True,
        limit=None,
    )
    router_rows: list[dict[str, str]] = []
    sft_rows: list[dict[str, list[dict[str, str]]]] = []
    seen_router: set[tuple[str, str]] = set()
    seen_sft: set[tuple[str, str, str]] = set()

    for record in records:
        route = record.trace.route
        if route not in ROUTES:
            continue
        customer_text = redact_personal_data(
            record.customer_message.content,
            record.customer_values,
        )
        if not customer_text:
            continue
        router_key = (_normalize(customer_text), route)
        if router_key not in seen_router:
            router_rows.append({"text": customer_text, "label": route})
            seen_router.add(router_key)

        feedback = record.feedback
        if feedback.action != "edited" or not feedback.final_text:
            continue
        original_text = redact_personal_data(
            feedback.original_text,
            record.customer_values,
        )
        corrected_text = redact_personal_data(
            feedback.final_text,
            record.customer_values,
        )
        if not corrected_text:
            continue
        sft_key = (_normalize(customer_text), _normalize(corrected_text), route)
        if sft_key in seen_sft:
            continue
        sft_rows.append(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": (
                            f"Route: {route}\nCustomer message: {customer_text}\n"
                            f"Original draft: {original_text}"
                        ),
                    },
                    {"role": "assistant", "content": corrected_text},
                ]
            }
        )
        seen_sft.add(sft_key)

    output_dir.mkdir(parents=True, exist_ok=True)
    _write_jsonl_atomic(output_dir / "router_retrain.jsonl", router_rows)
    _write_jsonl_atomic(output_dir / "edits_sft.jsonl", sft_rows)
    return len(router_rows), len(sft_rows)


def _write_jsonl_atomic(path: Path, records: list[dict[str, Any]]) -> None:
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    with temporary_path.open("w", encoding="utf-8", newline="\n") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
        file.flush()
        os.fsync(file.fileno())
    os.replace(temporary_path, path)


def _normalize(text: str) -> str:
    return re.sub(r"\W+", " ", text.casefold(), flags=re.UNICODE).strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=FEEDBACK_DATA_DIR)
    args = parser.parse_args()

    with SessionLocal() as db:
        router_count, edit_count = export_feedback_datasets(
            db,
            output_dir=args.output_dir,
        )
    print(
        f"Exported {router_count} router example(s) and {edit_count} edited-reply "
        f"example(s) to {args.output_dir}."
    )


if __name__ == "__main__":
    main()
