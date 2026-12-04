from collections.abc import Iterable, Mapping
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from math import ceil

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import settings
from backend.db.models import AgentTrace, Message


FEEDBACK_ACTIONS = ("approved", "edited", "rejected")


def utc_day_bounds(report_date: date) -> tuple[datetime, datetime]:
    start = datetime.combine(report_date, datetime_time.min, tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    return start.replace(tzinfo=None), end.replace(tzinfo=None)


def as_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def feedback_accuracy_percent(
    feedback_counts: Mapping[str, int],
    *,
    minimum_feedback_count: int = 1,
) -> Decimal | None:
    if minimum_feedback_count < 1:
        raise ValueError("minimum_feedback_count must be at least one.")
    total = sum(feedback_counts.get(action, 0) for action in FEEDBACK_ACTIONS)
    if total < minimum_feedback_count:
        return None
    return (
        Decimal(feedback_counts.get("approved", 0))
        / Decimal(total)
        * Decimal(100)
    ).quantize(Decimal("0.1"))


def estimate_token_cost(
    trace_rows: Iterable[tuple[str | None, int | None, int | None]],
) -> tuple[Decimal | None, tuple[str, ...]]:
    total_cost = Decimal(0)
    unpriced_providers: set[str] = set()
    for provider_value, input_value, output_value in trace_rows:
        input_tokens = int(input_value or 0)
        output_tokens = int(output_value or 0)
        if not input_tokens and not output_tokens:
            continue
        provider = (provider_value or "unknown").lower()
        if provider == "groq":
            input_price = settings.groq_input_price_per_million_usd
            output_price = settings.groq_output_price_per_million_usd
        elif provider == "gemini":
            input_price = settings.gemini_input_price_per_million_usd
            output_price = settings.gemini_output_price_per_million_usd
        elif provider in {"rules", "local"}:
            continue
        else:
            unpriced_providers.add(provider)
            continue
        if input_price == 0 and output_price == 0:
            unpriced_providers.add(provider)
        else:
            total_cost += (
                Decimal(input_tokens) * input_price
                + Decimal(output_tokens) * output_price
            ) / Decimal(1_000_000)
    return (
        None if unpriced_providers else total_cost.quantize(Decimal("0.000001")),
        tuple(sorted(unpriced_providers)),
    )


def estimate_token_cost_minor(
    provider: str | None,
    input_tokens: int | None,
    output_tokens: int | None,
) -> int | None:
    provider_name = (provider or "unknown").lower()
    if not (input_tokens or output_tokens):
        return 0 if provider_name in {"rules", "local"} else None
    cost_usd, _ = estimate_token_cost(
        [(provider, input_tokens, output_tokens)]
    )
    if cost_usd is None:
        return None
    return int(
        (cost_usd * Decimal(100)).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )


def response_time_samples(
    db: Session,
    start_at: datetime,
    end_at: datetime,
) -> list[tuple[datetime, Decimal]]:
    rows = db.execute(
        select(
            Message.created_at,
            func.min(AgentTrace.started_at),
            func.max(AgentTrace.finished_at),
        )
        .join(AgentTrace, AgentTrace.message_id == Message.id)
        .where(
            Message.role == "customer",
            Message.created_at >= start_at,
            Message.created_at < end_at,
        )
        .group_by(Message.id, Message.created_at)
    ).all()
    samples = []
    for message_created_at, started_at, finished_at in rows:
        if started_at is None or finished_at is None:
            continue
        started = as_utc_naive(started_at)
        finished = as_utc_naive(finished_at)
        if finished < started:
            continue
        samples.append(
            (
                message_created_at,
                Decimal(str((finished - started).total_seconds())),
            )
        )
    return samples


def response_time_statistics(
    durations_seconds: Iterable[Decimal],
) -> tuple[Decimal | None, Decimal | None]:
    durations = sorted(durations_seconds)
    if not durations:
        return None, None
    average = sum(durations, Decimal(0)) / Decimal(len(durations))
    p95_index = max(0, ceil(Decimal("0.95") * len(durations)) - 1)
    return average, durations[p95_index]
