"""Create reviewable prompt-rule suggestions from recent human feedback."""

import argparse
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from backend.db.database import SessionLocal
from backend.feedback.learning import (
    SUGGESTED_RULES_PATH,
    load_feedback_records,
    redact_personal_data,
)


LOOKBACK_DAYS = 90
MAX_RECORDS = 500
MIN_REPEATED_REASON = 2
MAX_SUGGESTIONS = 12


def generate_suggested_rules(
    db: Session,
    *,
    output_path: Path = SUGGESTED_RULES_PATH,
    now: datetime | None = None,
    lookback_days: int = LOOKBACK_DAYS,
) -> int:
    current_time = now or datetime.now(timezone.utc)
    records = load_feedback_records(
        db,
        actions=("edited", "rejected"),
        since=current_time - timedelta(days=lookback_days),
        limit=MAX_RECORDS,
    )
    grouped: dict[tuple[str, str], tuple[str, int]] = {}
    for record in records:
        if not record.feedback.reason:
            continue
        reason = redact_personal_data(
            record.feedback.reason,
            record.customer_values,
        )
        normalized = " ".join(re.sub(r"[^\w]+", " ", reason.casefold()).split())
        if len(normalized) < 8:
            continue
        key = (record.trace.route, normalized)
        prior_reason, count = grouped.get(key, (reason, 0))
        grouped[key] = (prior_reason, count + 1)

    candidates = sorted(
        (
            (route, reason, count)
            for (route, _), (reason, count) in grouped.items()
            if count >= MIN_REPEATED_REASON
        ),
        key=lambda item: (-item[2], item[0], item[1].casefold()),
    )[:MAX_SUGGESTIONS]
    timestamp = current_time.astimezone(timezone.utc).isoformat()
    lines = [
        "# Suggested prompt-rule updates",
        "",
        f"<!-- last_learn_run: {timestamp} -->",
        "",
        "Generated from de-identified human review feedback. These suggestions "
        "are not active. An administrator must review and copy approved bullets "
        "to `approved_rules.md` before they affect prompts.",
        "",
        f"Lookback: {lookback_days} days; reviewed edits/rejections analyzed: {len(records)}.",
        "",
    ]
    if not candidates:
        lines.extend(
            [
                "No repeated reviewer guidance met the minimum evidence threshold "
                f"of {MIN_REPEATED_REASON} records.",
                "",
            ]
        )
    else:
        for index, (route, reason, count) in enumerate(candidates, start=1):
            lines.extend(
                [
                    f"## Candidate {index}: {route}",
                    "",
                    f"- Evidence: this de-identified reviewer note appeared {count} times.",
                    f"- Suggested rule: For {route} cases, follow this reviewer guidance: "
                    f"{reason}",
                    "- Status: awaiting administrator review.",
                    "",
                ]
            )

    _write_text_atomic(output_path, "\n".join(lines))
    return len(candidates)


def _write_text_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    with temporary_path.open("w", encoding="utf-8", newline="\n") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temporary_path, path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=LOOKBACK_DAYS)
    args = parser.parse_args()
    if not 1 <= args.days <= 365:
        raise ValueError("--days must be between 1 and 365.")

    with SessionLocal() as db:
        count = generate_suggested_rules(db, lookback_days=args.days)
    print(
        f"Wrote {count} reviewable rule suggestion(s) to {SUGGESTED_RULES_PATH}. "
        "No rule was activated."
    )


if __name__ == "__main__":
    main()
