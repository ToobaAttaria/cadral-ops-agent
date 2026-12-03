"""Privacy-safe retrieval of reviewed examples for specialist prompts."""

import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

from rank_bm25 import BM25Okapi
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.db.models import AgentTrace, Conversation, Customer, Feedback, Message


PROJECT_ROOT = Path(__file__).resolve().parents[2]
FEEDBACK_DATA_DIR = PROJECT_ROOT / "data" / "feedback"
SUGGESTED_RULES_PATH = FEEDBACK_DATA_DIR / "suggested_rules.md"
APPROVED_RULES_PATH = FEEDBACK_DATA_DIR / "approved_rules.md"

ROUTES = ("support", "orders", "escalation")
SPECIALIST_ROUTES = ("support", "orders")
REVIEW_ACTIONS = ("approved", "edited", "rejected")
MAX_CANDIDATES = 250
MAX_EXAMPLES_PER_PROMPT = 3
MAX_EXAMPLE_PROMPT_TOKENS = 850
MAX_APPROVED_RULES = 10
MAX_APPROVED_RULE_TOKENS = 400
MAX_APPROVED_RULE_FILE_BYTES = 16_384
MAX_SUGGESTED_RULE_FILE_BYTES = 32_768

_TOKEN_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)
_EMAIL_PATTERN = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_PHONE_PATTERN = re.compile(
    r"(?<!\w)(?:(?:\+|00)\d{1,3}[\s().-]*|0\d{2,4}[\s.-]+)"
    r"(?:\d[\s().-]*){6,12}\d(?!\w)"
)
_ORDER_ID_PATTERN = re.compile(
    r"\b(?:CAD|ORD)-[A-Z]{2,5}-\d{3,}\b"
    r"|\border\s*(?:id|number|no\.?)\s*[:#-]?\s*[A-Z0-9][A-Z0-9-]{3,}\b"
    r"|\border\s*[#:-]\s*[A-Z0-9][A-Z0-9-]{3,}\b",
    re.IGNORECASE,
)
_POSTCODE_PATTERN = re.compile(
    r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b",
    re.IGNORECASE,
)
_ADDRESS_PATTERN = re.compile(
    r"\b\d{1,5}\s+(?:[\w.'-]+\s+){0,4}"
    r"(?:street|st|road|rd|avenue|ave|lane|ln|drive|dr|close|crescent|court|ct)\b",
    re.IGNORECASE,
)
_LAST_LEARN_RUN_PATTERN = re.compile(
    r"^<!-- last_learn_run: ([^\s]+) -->\r?$", re.MULTILINE
)


@dataclass(frozen=True)
class FeedbackRecord:
    feedback: Feedback
    trace: AgentTrace
    customer_message: Message
    customer_values: tuple[str, ...]


def load_feedback_records(
    db: Session,
    *,
    actions: tuple[str, ...] | None = None,
    routes: tuple[str, ...] = ROUTES,
    eligible_only: bool = False,
    successful_trace_only: bool = False,
    since: datetime | None = None,
    limit: int | None = MAX_CANDIDATES,
) -> list[FeedbackRecord]:
    statement = (
        select(Feedback, AgentTrace, Message, Customer.display_name, Customer.email, Customer.external_reference)
        .join(AgentTrace, Feedback.agent_trace_id == AgentTrace.id)
        .join(Message, AgentTrace.message_id == Message.id)
        .join(Conversation, AgentTrace.conversation_id == Conversation.id)
        .outerjoin(Customer, Conversation.customer_id == Customer.id)
        .where(
            Message.role == "customer",
            Message.conversation_id == AgentTrace.conversation_id,
            AgentTrace.route.in_(routes),
        )
        .order_by(Feedback.created_at.desc(), Feedback.id.desc())
    )
    if actions is not None:
        statement = statement.where(Feedback.action.in_(actions))
    if eligible_only:
        statement = statement.where(Feedback.is_usable_for_training.is_(True))
    if successful_trace_only:
        statement = statement.where(AgentTrace.status == "success")
    if since is not None:
        statement = statement.where(Feedback.created_at >= since)
    if limit is not None:
        statement = statement.limit(limit)

    records = []
    for row in db.execute(statement):
        feedback, trace, message, display_name, email, external_reference = row
        records.append(
            FeedbackRecord(
                feedback=feedback,
                trace=trace,
                customer_message=message,
                customer_values=tuple(
                    value
                    for value in (display_name, email, external_reference)
                    if value
                ),
            )
        )
    return records


def redact_personal_data(text: str, known_values: Iterable[str] = ()) -> str:
    redacted = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", text)
    redacted = _PHONE_PATTERN.sub("[REDACTED_PHONE]", redacted)
    redacted = _ORDER_ID_PATTERN.sub("[REDACTED_ORDER_ID]", redacted)
    redacted = _POSTCODE_PATTERN.sub("[REDACTED_POSTCODE]", redacted)
    redacted = _ADDRESS_PATTERN.sub("[REDACTED_ADDRESS]", redacted)
    for value in sorted(set(known_values), key=len, reverse=True):
        normalized_value = value.strip()
        if len(normalized_value) < 3:
            continue
        redacted = re.sub(
            rf"(?<!\w){re.escape(normalized_value)}(?!\w)",
            "[REDACTED_PERSONAL_DATA]",
            redacted,
            flags=re.IGNORECASE,
        )
    return " ".join(redacted.split())


def retrieve_past_corrections(
    db: Session,
    *,
    route: str,
    message: str,
) -> list[dict[str, str]]:
    if route not in SPECIALIST_ROUTES:
        return []

    records = load_feedback_records(
        db,
        actions=REVIEW_ACTIONS,
        routes=(route,),
        successful_trace_only=True,
        limit=MAX_CANDIDATES,
    )
    query_tokens = _tokens(redact_personal_data(message))
    if not query_tokens:
        return []

    candidates: list[tuple[FeedbackRecord, dict[str, str], list[str]]] = []
    for record in records:
        if record.trace.route != route:
            continue
        feedback = record.feedback
        customer_message = _bounded(
            redact_personal_data(
                record.customer_message.content,
                record.customer_values,
            ),
            180,
        )
        if not customer_message:
            continue
        if feedback.action == "rejected":
            reason = redact_personal_data(feedback.reason or "", record.customer_values)
            if not reason:
                continue
            example = {
                "route": route,
                "action": "rejected",
                "customer_message": customer_message,
                "original_reply": _bounded(
                    redact_personal_data(feedback.original_text, record.customer_values),
                    180,
                ),
                "final_reply": "",
                "reason": _bounded(reason, 140),
            }
        else:
            final_text = feedback.final_text or (
                feedback.original_text if feedback.action == "approved" else ""
            )
            if not final_text:
                continue
            example = {
                "route": route,
                "action": feedback.action,
                "customer_message": customer_message,
                "original_reply": _bounded(
                    redact_personal_data(feedback.original_text, record.customer_values),
                    180,
                ),
                "final_reply": _bounded(
                    redact_personal_data(final_text, record.customer_values),
                    240,
                ),
                "reason": _bounded(
                    redact_personal_data(feedback.reason or "", record.customer_values),
                    120,
                ),
            }
        tokens = _tokens(example["customer_message"])
        if tokens:
            candidates.append((record, example, tokens))

    if not candidates or not any(
        set(query_tokens).intersection(document_tokens)
        for _, _, document_tokens in candidates
    ):
        return []
    bm25 = BM25Okapi([document_tokens for _, _, document_tokens in candidates])
    scores = bm25.get_scores(query_tokens)
    ranked_indices = sorted(
        range(len(candidates)),
        key=lambda index: (
            scores[index],
            candidates[index][0].feedback.created_at,
            candidates[index][0].feedback.id,
        ),
        reverse=True,
    )

    selected: list[dict[str, str]] = []
    for index in ranked_indices:
        if not set(query_tokens).intersection(candidates[index][2]):
            continue
        selected.append(candidates[index][1])
        if len(selected) == MAX_EXAMPLES_PER_PROMPT:
            break
    return _fit_examples_to_prompt(selected)


def format_past_corrections(examples: list[dict[str, str]]) -> str:
    fitted_examples = _fit_examples_to_prompt(examples)
    if not fitted_examples:
        return ""
    lines = ["Past corrections (de-identified, reviewed examples):"]
    for index, example in enumerate(fitted_examples, start=1):
        if example["action"] == "rejected":
            lines.append(
                f"{index}. Avoid this response: {example['original_reply']}. "
                f"Reviewer guidance: {example['reason']}"
            )
        else:
            label = "Approved example" if example["action"] == "approved" else "Correction"
            lines.append(
                f"{index}. {label} for customer question "
                f"'{example['customer_message']}': original reply "
                f"'{example['original_reply']}'; reviewed reply "
                f"'{example['final_reply']}'."
            )
    return "\n".join(lines)


def read_approved_prompt_rules(
    path: Path = APPROVED_RULES_PATH,
) -> list[str]:
    if not path.exists():
        return []
    content = _read_bounded_text(path, MAX_APPROVED_RULE_FILE_BYTES)
    selected: list[str] = []
    for line in content.splitlines():
        candidate = line.strip()
        if not candidate.startswith("- "):
            continue
        rule = redact_personal_data(candidate[2:])[:240]
        if not rule:
            continue
        proposed = selected + [rule]
        if (
            len(proposed) > MAX_APPROVED_RULES
            or estimated_token_count("\n".join(proposed)) > MAX_APPROVED_RULE_TOKENS
        ):
            break
        selected.append(rule)
    return selected


def count_learning_examples(db: Session) -> int:
    valid_example = or_(
        Feedback.action.in_(("approved", "edited")),
        (
            (Feedback.action == "rejected")
            & (Feedback.reason.is_not(None))
            & (func.trim(Feedback.reason) != "")
        ),
    )
    statement = (
        select(AgentTrace.route, func.count(Feedback.id))
        .join(AgentTrace, Feedback.agent_trace_id == AgentTrace.id)
        .join(Message, AgentTrace.message_id == Message.id)
        .where(
            AgentTrace.route.in_(SPECIALIST_ROUTES),
            AgentTrace.status == "success",
            Message.role == "customer",
            valid_example,
        )
        .group_by(AgentTrace.route)
    )
    return sum(
        min(int(count), MAX_CANDIDATES)
        for route, count in db.execute(statement)
        if route in SPECIALIST_ROUTES
    )


def count_training_eligible_records(db: Session) -> int:
    statement = (
        select(func.count(Feedback.id))
        .join(AgentTrace, Feedback.agent_trace_id == AgentTrace.id)
        .join(Message, AgentTrace.message_id == Message.id)
        .where(
            Feedback.action.in_(REVIEW_ACTIONS),
            Feedback.is_usable_for_training.is_(True),
            AgentTrace.route.in_(ROUTES),
            AgentTrace.status == "success",
            Message.role == "customer",
        )
    )
    return int(db.scalar(statement) or 0)


def estimated_token_count(text: str) -> int:
    return math.ceil(len(text.encode("utf-8")) / 3)


def read_last_learn_run(path: Path = SUGGESTED_RULES_PATH) -> str | None:
    if not path.exists():
        return None
    content = _read_bounded_text(path, MAX_SUGGESTED_RULE_FILE_BYTES)
    match = _LAST_LEARN_RUN_PATTERN.search(content)
    return match.group(1) if match else None


def _read_bounded_text(path: Path, maximum_bytes: int) -> str:
    with path.open("rb") as file:
        content = file.read(maximum_bytes + 1)
    if len(content) > maximum_bytes:
        raise ValueError(f"{path.name} exceeds the {maximum_bytes}-byte limit.")
    return content.decode("utf-8")


def _fit_examples_to_prompt(
    examples: list[dict[str, str]],
) -> list[dict[str, str]]:
    selected: list[dict[str, str]] = []
    for example in examples[:MAX_EXAMPLES_PER_PROMPT]:
        candidate = selected + [example]
        if estimated_token_count(format_past_corrections_unbounded(candidate)) > MAX_EXAMPLE_PROMPT_TOKENS:
            continue
        selected.append(example)
    return selected


def format_past_corrections_unbounded(examples: list[dict[str, str]]) -> str:
    lines = ["Past corrections (de-identified, reviewed examples):"]
    for index, example in enumerate(examples, start=1):
        if example["action"] == "rejected":
            lines.append(
                f"{index}. Avoid this response: {example['original_reply']}. "
                f"Reviewer guidance: {example['reason']}"
            )
        else:
            label = "Approved example" if example["action"] == "approved" else "Correction"
            lines.append(
                f"{index}. {label} for customer question "
                f"'{example['customer_message']}': original reply "
                f"'{example['original_reply']}'; reviewed reply "
                f"'{example['final_reply']}'."
            )
    return "\n".join(lines)


def _bounded(text: str, limit: int) -> str:
    return " ".join(text.split())[:limit].strip()


def _tokens(text: str) -> list[str]:
    return [token.casefold() for token in _TOKEN_PATTERN.findall(text)]
