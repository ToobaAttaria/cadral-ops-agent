from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from decimal import Decimal
from typing import Literal, TypedDict

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from backend.auth import require_roles
from backend.db.database import get_db
from backend.db.models import (
    AgentTrace,
    Conversation,
    Escalation,
    Feedback,
    Message,
    Refund,
    ToolCall,
)
from backend.reports.metrics import (
    FEEDBACK_ACTIONS,
    estimate_token_cost,
    feedback_accuracy_percent,
    response_time_samples,
    response_time_statistics,
    utc_day_bounds,
)


router = APIRouter(
    prefix="/api/v1/analytics",
    tags=["analytics"],
    dependencies=[Depends(require_roles("admin"))],
)
MINIMUM_ACCURACY_FEEDBACK_COUNT = 5
MAXIMUM_RANGE_DAYS = 366


class ConversationMetric(TypedDict):
    channel: str
    created_at: datetime
    has_ai_reply: bool
    has_escalation: bool
    has_human_review: bool
    has_failure: bool


class PeriodData(TypedDict):
    conversations: list[ConversationMetric]
    feedback_by_day: dict[date, dict[str, int]]
    token_usage_by_day: dict[date, list[tuple[str | None, int, int]]]
    refunds_by_day: dict[date, tuple[int, int]]
    escalations_by_day: dict[date, int]
    response_samples: list[tuple[datetime, Decimal]]


class ChannelVolume(BaseModel):
    channel: str
    count: int


class TopIssue(BaseModel):
    issue: str
    count: int


class AnalyticsSummaryResponse(BaseModel):
    from_date: date
    to_date: date
    conversation_count: int
    auto_resolution_percent: float | None
    auto_resolution_status: str
    average_response_time_ms: float | None
    p95_response_time_ms: float | None
    cost_per_conversation_usd: float | None
    total_token_cost_usd: float | None
    token_cost_status: str
    unpriced_providers: list[str]
    conversation_volume_by_channel: list[ChannelVolume]
    top_issues: list[TopIssue]
    escalation_count: int
    refund_count: int
    refund_total_gbp: float
    ai_accuracy_percent: float | None
    ai_accuracy_status: str
    feedback_count: int
    updated_at: str


class AnalyticsTimeseriesPoint(BaseModel):
    date: date
    accuracy_percent: float | None
    accuracy_status: str
    feedback_count: int
    auto_resolution_percent: float | None
    auto_resolution_status: str
    conversation_count: int
    conversation_volume_by_channel: list[ChannelVolume]
    total_token_cost_usd: float | None
    cost_per_conversation_usd: float | None
    token_cost_status: str
    average_response_time_ms: float | None
    p95_response_time_ms: float | None


class AnalyticsTimeseriesResponse(BaseModel):
    from_date: date
    to_date: date
    bucket: Literal["day"]
    items: list[AnalyticsTimeseriesPoint]


@router.get("/summary", response_model=AnalyticsSummaryResponse)
def get_analytics_summary(
    from_date: date = Query(alias="from"),
    to_date: date = Query(alias="to"),
    db: Session = Depends(get_db),
) -> AnalyticsSummaryResponse:
    start_at, end_at = _date_range_bounds(from_date, to_date)
    data = _load_period_data(db, start_at, end_at)
    conversation_count = len(data["conversations"])
    auto_resolved_count = sum(
        _is_auto_resolved(conversation) for conversation in data["conversations"]
    )
    channel_counts: dict[str, int] = defaultdict(int)
    for conversation in data["conversations"]:
        channel_counts[_public_channel(conversation["channel"])] += 1

    feedback_counts = _sum_action_counts(data["feedback_by_day"].values())
    accuracy = feedback_accuracy_percent(
        feedback_counts,
        minimum_feedback_count=MINIMUM_ACCURACY_FEEDBACK_COUNT,
    )
    token_rows = [
        row for rows in data["token_usage_by_day"].values() for row in rows
    ]
    token_cost, unpriced_providers = (
        estimate_token_cost(token_rows) if token_rows else (None, ())
    )
    average_seconds, p95_seconds = response_time_statistics(
        duration for _, duration in data["response_samples"]
    )
    refund_count = sum(count for count, _ in data["refunds_by_day"].values())
    refund_total_minor = sum(amount for _, amount in data["refunds_by_day"].values())
    channel_volume = [
        ChannelVolume(channel=channel, count=count)
        for channel, count in sorted(channel_counts.items())
    ]
    top_issue_rows = db.execute(
        select(AgentTrace.route, func.count(func.distinct(Message.id)))
        .join(Message, Message.id == AgentTrace.message_id)
        .where(
            AgentTrace.specialist == "router",
            Message.role == "customer",
            Message.created_at >= start_at,
            Message.created_at < end_at,
        )
        .group_by(AgentTrace.route)
        .order_by(func.count(func.distinct(Message.id)).desc(), AgentTrace.route)
        .limit(5)
    ).all()

    return AnalyticsSummaryResponse(
        from_date=from_date,
        to_date=to_date,
        conversation_count=conversation_count,
        auto_resolution_percent=_as_float(
            _percentage(auto_resolved_count, conversation_count)
        ),
        auto_resolution_status=(
            "available" if conversation_count else "no_conversations"
        ),
        average_response_time_ms=_seconds_to_ms(average_seconds),
        p95_response_time_ms=_seconds_to_ms(p95_seconds),
        cost_per_conversation_usd=_cost_per_conversation(token_cost, conversation_count),
        total_token_cost_usd=_as_float(token_cost),
        token_cost_status=_token_cost_status(
            unpriced_providers,
            has_usage=bool(token_rows),
        ),
        unpriced_providers=list(unpriced_providers),
        conversation_volume_by_channel=channel_volume,
        top_issues=[
            TopIssue(issue=str(issue), count=int(count))
            for issue, count in top_issue_rows
        ],
        escalation_count=sum(data["escalations_by_day"].values()),
        refund_count=refund_count,
        refund_total_gbp=float(
            (Decimal(refund_total_minor) / Decimal(100)).quantize(Decimal("0.01"))
        ),
        ai_accuracy_percent=_as_float(accuracy),
        ai_accuracy_status=_accuracy_status(accuracy),
        feedback_count=sum(feedback_counts.values()),
        updated_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    )


@router.get("/timeseries", response_model=AnalyticsTimeseriesResponse)
def get_analytics_timeseries(
    from_date: date = Query(alias="from"),
    to_date: date = Query(alias="to"),
    bucket: Literal["day"] = "day",
    db: Session = Depends(get_db),
) -> AnalyticsTimeseriesResponse:
    start_at, end_at = _date_range_bounds(from_date, to_date)
    data = _load_period_data(db, start_at, end_at)
    conversations_by_day: dict[date, list[ConversationMetric]] = defaultdict(list)
    for conversation in data["conversations"]:
        conversations_by_day[conversation["created_at"].date()].append(conversation)

    response_by_day: dict[date, list[Decimal]] = defaultdict(list)
    for created_at, duration in data["response_samples"]:
        response_by_day[created_at.date()].append(duration)

    items = []
    current_day = from_date
    while current_day <= to_date:
        day_conversations = conversations_by_day[current_day]
        count = len(day_conversations)
        by_channel: dict[str, int] = defaultdict(int)
        for conversation in day_conversations:
            by_channel[_public_channel(conversation["channel"])] += 1
        auto_resolved_count = sum(
            _is_auto_resolved(conversation) for conversation in day_conversations
        )

        feedback_counts = data["feedback_by_day"].get(current_day, {})
        accuracy = feedback_accuracy_percent(
            feedback_counts,
            minimum_feedback_count=MINIMUM_ACCURACY_FEEDBACK_COUNT,
        )
        token_rows = data["token_usage_by_day"].get(current_day, [])
        token_cost, unpriced_providers = (
            estimate_token_cost(token_rows) if token_rows else (None, ())
        )
        average_seconds, p95_seconds = response_time_statistics(
            response_by_day.get(current_day, [])
        )
        items.append(
            AnalyticsTimeseriesPoint(
                date=current_day,
                accuracy_percent=_as_float(accuracy),
                accuracy_status=_accuracy_status(accuracy),
                feedback_count=sum(feedback_counts.values()),
                auto_resolution_percent=_as_float(
                    _percentage(auto_resolved_count, count)
                ),
                auto_resolution_status="available" if count else "no_conversations",
                conversation_count=count,
                conversation_volume_by_channel=[
                    ChannelVolume(channel=channel, count=channel_count)
                    for channel, channel_count in sorted(by_channel.items())
                ],
                total_token_cost_usd=_as_float(token_cost),
                cost_per_conversation_usd=_cost_per_conversation(token_cost, count),
                token_cost_status=_token_cost_status(
                    unpriced_providers,
                    has_usage=bool(token_rows),
                ),
                average_response_time_ms=_seconds_to_ms(average_seconds),
                p95_response_time_ms=_seconds_to_ms(p95_seconds),
            )
        )
        current_day += timedelta(days=1)

    return AnalyticsTimeseriesResponse(
        from_date=from_date,
        to_date=to_date,
        bucket=bucket,
        items=items,
    )


def _date_range_bounds(from_date: date, to_date: date) -> tuple[datetime, datetime]:
    if from_date > to_date:
        raise HTTPException(status_code=422, detail="'from' must be on or before 'to'.")
    if (to_date - from_date).days + 1 > MAXIMUM_RANGE_DAYS:
        raise HTTPException(
            status_code=422,
            detail=f"Date range must not exceed {MAXIMUM_RANGE_DAYS} days.",
        )
    if to_date == date.max:
        raise HTTPException(status_code=422, detail="'to' is outside the supported date range.")
    start_at, _ = utc_day_bounds(from_date)
    end_at = datetime.combine(
        to_date + timedelta(days=1),
        datetime_time.min,
        tzinfo=timezone.utc,
    ).replace(tzinfo=None)
    return start_at, end_at


def _load_period_data(
    db: Session,
    start_at: datetime,
    end_at: datetime,
) -> PeriodData:
    has_ai_reply = exists(
        select(Message.id).where(
            Message.conversation_id == Conversation.id,
            Message.role == "assistant",
            Message.delivery_status.in_(("queued", "sent")),
        )
    ).correlate(Conversation)
    has_escalation = or_(
        Conversation.status == "escalated",
        exists(
            select(Escalation.id).where(Escalation.conversation_id == Conversation.id)
        ).correlate(Conversation),
    )
    has_human_review = exists(
        select(Feedback.id)
        .join(Message, Feedback.message_id == Message.id)
        .where(Message.conversation_id == Conversation.id)
    ).correlate(Conversation)
    has_failed_tool = exists(
        select(ToolCall.id)
        .join(AgentTrace, ToolCall.agent_trace_id == AgentTrace.id)
        .where(
            AgentTrace.conversation_id == Conversation.id,
            ToolCall.status == "failed",
        )
    ).correlate(Conversation)
    has_failed_trace = exists(
        select(AgentTrace.id).where(
            AgentTrace.conversation_id == Conversation.id,
            AgentTrace.status == "failed",
        )
    ).correlate(Conversation)
    has_failed_reply = exists(
        select(Message.id).where(
            Message.conversation_id == Conversation.id,
            Message.role == "assistant",
            Message.delivery_status == "failed",
        )
    ).correlate(Conversation)
    conversation_rows = db.execute(
        select(
            Conversation.channel,
            Conversation.created_at,
            has_ai_reply.label("has_ai_reply"),
            has_escalation.label("has_escalation"),
            has_human_review.label("has_human_review"),
            or_(
                Conversation.status == "failed",
                has_failed_tool,
                has_failed_trace,
                has_failed_reply,
            ).label("has_failure"),
        ).where(
            Conversation.created_at >= start_at,
            Conversation.created_at < end_at,
        )
    ).all()
    conversations: list[ConversationMetric] = [
        {
            "channel": row.channel,
            "created_at": row.created_at,
            "has_ai_reply": bool(row.has_ai_reply),
            "has_escalation": bool(row.has_escalation),
            "has_human_review": bool(row.has_human_review),
            "has_failure": bool(row.has_failure),
        }
        for row in conversation_rows
    ]

    feedback_by_day: dict[date, dict[str, int]] = defaultdict(dict)
    for day_value, action, count in db.execute(
        select(
            func.date(Feedback.created_at),
            Feedback.action,
            func.count(Feedback.id),
        )
        .where(
            Feedback.action.in_(FEEDBACK_ACTIONS),
            Feedback.created_at >= start_at,
            Feedback.created_at < end_at,
        )
        .group_by(func.date(Feedback.created_at), Feedback.action)
    ).all():
        feedback_by_day[_to_date(day_value)][action] = int(count)

    token_usage_by_day: dict[date, list[tuple[str | None, int, int]]] = defaultdict(list)
    for day_value, provider, input_tokens, output_tokens in db.execute(
        select(
            func.date(AgentTrace.created_at),
            AgentTrace.provider,
            func.sum(func.coalesce(AgentTrace.input_tokens, 0)),
            func.sum(func.coalesce(AgentTrace.output_tokens, 0)),
        )
        .where(
            AgentTrace.created_at >= start_at,
            AgentTrace.created_at < end_at,
        )
        .group_by(func.date(AgentTrace.created_at), AgentTrace.provider)
    ).all():
        token_usage_by_day[_to_date(day_value)].append(
            (provider, int(input_tokens or 0), int(output_tokens or 0))
        )

    refunds_by_day: dict[date, tuple[int, int]] = {}
    for day_value, count, amount_minor in db.execute(
        select(
            func.date(Refund.created_at),
            func.count(Refund.id),
            func.coalesce(func.sum(Refund.amount_minor), 0),
        )
        .where(
            Refund.currency == "GBP",
            Refund.created_at >= start_at,
            Refund.created_at < end_at,
        )
        .group_by(func.date(Refund.created_at))
    ).all():
        refunds_by_day[_to_date(day_value)] = (int(count), int(amount_minor))

    escalations_by_day = {
        _to_date(day_value): int(count)
        for day_value, count in db.execute(
            select(func.date(Escalation.created_at), func.count(Escalation.id))
            .where(
                Escalation.created_at >= start_at,
                Escalation.created_at < end_at,
            )
            .group_by(func.date(Escalation.created_at))
        ).all()
    }

    return {
        "conversations": conversations,
        "feedback_by_day": feedback_by_day,
        "token_usage_by_day": token_usage_by_day,
        "refunds_by_day": refunds_by_day,
        "escalations_by_day": escalations_by_day,
        "response_samples": response_time_samples(db, start_at, end_at),
    }


def _sum_action_counts(
    grouped_counts: Iterable[Mapping[str, int]],
) -> dict[str, int]:
    totals: dict[str, int] = defaultdict(int)
    for daily_counts in grouped_counts:
        for action, count in daily_counts.items():
            totals[action] += count
    return dict(totals)


def _to_date(value: date | datetime | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def _public_channel(channel: str) -> str:
    return "web" if channel == "webchat" else channel


def _percentage(numerator: int, denominator: int) -> Decimal | None:
    if denominator == 0:
        return None
    return (Decimal(numerator) / Decimal(denominator) * Decimal(100)).quantize(
        Decimal("0.1")
    )


def _is_auto_resolved(conversation: ConversationMetric) -> bool:
    return (
        conversation["has_ai_reply"]
        and not conversation["has_escalation"]
        and not conversation["has_human_review"]
        and not conversation["has_failure"]
    )


def _seconds_to_ms(seconds: Decimal | None) -> float | None:
    if seconds is None:
        return None
    return float((seconds * Decimal(1000)).quantize(Decimal("0.1")))


def _cost_per_conversation(
    total_cost: Decimal | None,
    conversation_count: int,
) -> float | None:
    if total_cost is None or conversation_count == 0:
        return None
    return float((total_cost / Decimal(conversation_count)).quantize(Decimal("0.000001")))


def _as_float(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _accuracy_status(accuracy: Decimal | None) -> str:
    return "available" if accuracy is not None else "not enough feedback yet"


def _token_cost_status(
    unpriced_providers: tuple[str, ...],
    *,
    has_usage: bool,
) -> str:
    if not has_usage:
        return "not available (no token usage recorded)"
    if not unpriced_providers:
        return "available"
    return "not available (pricing not configured for " + ", ".join(unpriced_providers) + ")"
