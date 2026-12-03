import argparse
import html
import logging
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from decimal import Decimal
from email.utils import parseaddr
from typing import Callable, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import settings
from backend.db.database import SessionLocal, initialize_database
from backend.db.models import (
    AgentTrace,
    Conversation,
    Escalation,
    Feedback,
    Message,
    Outbox,
    Refund,
)
from backend.outbox import enqueue_outbox, process_outbox_item


LOGGER = logging.getLogger(__name__)
REPORT_SUBJECT_PREFIX = "Cadral Daily Management Report"
FEEDBACK_ACTIONS = ("approved", "edited", "rejected")
SessionFactory = Callable[[], Session]


@dataclass(frozen=True)
class DailyReport:
    report_date: date
    conversation_count: int
    conversation_volume: tuple[tuple[str, int], ...]
    top_intents: tuple[tuple[str, int], ...]
    refund_count: int
    refund_total_gbp: Decimal
    escalation_count: int
    feedback_counts: tuple[tuple[str, int], ...]
    ai_accuracy_percent: Decimal | None
    average_response_seconds: Decimal | None
    input_tokens: int
    output_tokens: int
    token_cost_usd: Decimal | None
    unpriced_providers: tuple[str, ...]


def build_daily_report(db: Session, report_date: date) -> DailyReport:
    start_at, end_at = _utc_day_bounds(report_date)

    conversation_rows = db.execute(
        select(Conversation.channel, func.count(Conversation.id))
        .where(
            Conversation.created_at >= start_at,
            Conversation.created_at < end_at,
        )
        .group_by(Conversation.channel)
        .order_by(func.count(Conversation.id).desc(), Conversation.channel)
    ).all()
    conversation_volume = tuple(
        (str(channel), int(count)) for channel, count in conversation_rows
    )

    intent_rows = db.execute(
        select(AgentTrace.route, func.count(AgentTrace.id))
        .join(Message, Message.id == AgentTrace.message_id)
        .where(
            AgentTrace.specialist == "router",
            Message.role == "customer",
            Message.created_at >= start_at,
            Message.created_at < end_at,
        )
        .group_by(AgentTrace.route)
        .order_by(func.count(AgentTrace.id).desc(), AgentTrace.route)
        .limit(5)
    ).all()
    top_intents = tuple((str(route), int(count)) for route, count in intent_rows)

    refund_count, refund_minor = db.execute(
        select(
            func.count(Refund.id),
            func.coalesce(func.sum(Refund.amount_minor), 0),
        ).where(
            Refund.currency == "GBP",
            Refund.created_at >= start_at,
            Refund.created_at < end_at,
        )
    ).one()

    escalation_count = int(
        db.scalar(
            select(func.count(Escalation.id)).where(
                Escalation.created_at >= start_at,
                Escalation.created_at < end_at,
            )
        )
        or 0
    )

    feedback_rows = db.execute(
        select(Feedback.action, func.count(Feedback.id))
        .where(
            Feedback.action.in_(FEEDBACK_ACTIONS),
            Feedback.created_at >= start_at,
            Feedback.created_at < end_at,
        )
        .group_by(Feedback.action)
    ).all()
    feedback_counts = {action: int(count) for action, count in feedback_rows}
    reviewed_count = sum(feedback_counts.values())
    accuracy = (
        (
            Decimal(feedback_counts.get("approved", 0))
            / Decimal(reviewed_count)
            * Decimal(100)
        ).quantize(Decimal("0.1"))
        if reviewed_count
        else None
    )

    response_rows = db.execute(
        select(
            func.min(AgentTrace.started_at),
            func.max(AgentTrace.finished_at),
        )
        .join(Message, Message.id == AgentTrace.message_id)
        .where(
            Message.role == "customer",
            Message.created_at >= start_at,
            Message.created_at < end_at,
        )
        .group_by(AgentTrace.message_id)
    ).all()
    response_durations = [
        Decimal(
            str(
                (_as_utc_naive(finished) - _as_utc_naive(started)).total_seconds()
            )
        )
        for started, finished in response_rows
        if started is not None
        and finished is not None
        and finished >= started
    ]
    average_response_seconds = (
        (sum(response_durations, Decimal(0)) / len(response_durations)).quantize(
            Decimal("0.01")
        )
        if response_durations
        else None
    )

    trace_rows = db.execute(
        select(
            AgentTrace.provider,
            AgentTrace.input_tokens,
            AgentTrace.output_tokens,
        ).where(
            AgentTrace.created_at >= start_at,
            AgentTrace.created_at < end_at,
        )
    ).all()
    input_tokens = sum(int(row.input_tokens or 0) for row in trace_rows)
    output_tokens = sum(int(row.output_tokens or 0) for row in trace_rows)
    token_cost_usd = Decimal(0)
    unpriced_providers: set[str] = set()
    for row in trace_rows:
        input_count = int(row.input_tokens or 0)
        output_count = int(row.output_tokens or 0)
        if not input_count and not output_count:
            continue
        provider = (row.provider or "unknown").lower()
        if provider == "groq":
            token_cost_usd += (
                Decimal(input_count) * settings.groq_input_price_per_million_usd
                + Decimal(output_count) * settings.groq_output_price_per_million_usd
            ) / Decimal(1_000_000)
        elif provider in {"rules", "local"}:
            continue
        else:
            unpriced_providers.add(provider)
    final_token_cost = (
        None
        if unpriced_providers
        else token_cost_usd.quantize(Decimal("0.000001"))
    )

    return DailyReport(
        report_date=report_date,
        conversation_count=sum(count for _, count in conversation_volume),
        conversation_volume=conversation_volume,
        top_intents=top_intents,
        refund_count=int(refund_count),
        refund_total_gbp=(Decimal(int(refund_minor)) / Decimal(100)).quantize(
            Decimal("0.01")
        ),
        escalation_count=escalation_count,
        feedback_counts=tuple(
            (action, feedback_counts.get(action, 0)) for action in FEEDBACK_ACTIONS
        ),
        ai_accuracy_percent=accuracy,
        average_response_seconds=average_response_seconds,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        token_cost_usd=final_token_cost,
        unpriced_providers=tuple(sorted(unpriced_providers)),
    )


def render_text_report(report: DailyReport) -> str:
    lines = [
        f"Cadral Daily Management Report — {report.report_date.isoformat()} (UTC)",
        "",
        f"Conversations: {report.conversation_count}",
    ]
    lines.extend(
        f"  {channel}: {count}"
        for channel, count in report.conversation_volume
    )
    lines.extend(["", "Top issues / intents:"])
    if report.top_intents:
        lines.extend(f"  {intent}: {count}" for intent, count in report.top_intents)
    else:
        lines.append("  No routed messages")
    lines.extend(
        [
            "",
            f"Refunds issued: {report.refund_count} "
            f"(£{report.refund_total_gbp:.2f} GBP)",
            f"Escalations: {report.escalation_count}",
            f"AI accuracy (human-feedback proxy): {_accuracy_text(report)}",
            f"Average response time: {_response_time_text(report)}",
            f"Tokens: {report.input_tokens:,} input / {report.output_tokens:,} output",
            f"Estimated token cost: {_token_cost_text(report)}",
        ]
    )
    return "\n".join(lines)


def render_html_report(report: DailyReport) -> str:
    channel_rows = "".join(
        "<tr><td>{}</td><td>{}</td></tr>".format(
            html.escape(channel),
            count,
        )
        for channel, count in report.conversation_volume
    ) or '<tr><td colspan="2">No conversations</td></tr>'
    intent_rows = "".join(
        "<tr><td>{}</td><td>{}</td></tr>".format(html.escape(intent), count)
        for intent, count in report.top_intents
    ) or '<tr><td colspan="2">No routed messages</td></tr>'

    cost_text = html.escape(_token_cost_text(report))
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{REPORT_SUBJECT_PREFIX} — {report.report_date.isoformat()}</title>
  </head>
  <body style="margin:0;background:#f4f6f8;color:#18212b;font-family:Arial,sans-serif">
    <main style="max-width:680px;margin:24px auto;padding:28px;background:#fff;border-radius:12px">
      <h1 style="margin:0 0 6px;font-size:24px">Daily management report</h1>
      <p style="margin:0 0 24px;color:#596675">{report.report_date.isoformat()} (UTC)</p>
      <h2 style="font-size:17px">Conversations ({report.conversation_count})</h2>
      <table style="width:100%;border-collapse:collapse">
        <thead><tr><th align="left">Channel</th><th align="right">Count</th></tr></thead>
        <tbody>{channel_rows}</tbody>
      </table>
      <h2 style="font-size:17px;margin-top:24px">Top issues / intents</h2>
      <table style="width:100%;border-collapse:collapse">
        <thead><tr><th align="left">Intent</th><th align="right">Count</th></tr></thead>
        <tbody>{intent_rows}</tbody>
      </table>
      <h2 style="font-size:17px;margin-top:24px">Operations</h2>
      <ul>
        <li>Refunds issued: {report.refund_count} (£{report.refund_total_gbp:.2f} GBP)</li>
        <li>Escalations: {report.escalation_count}</li>
        <li>AI accuracy (human-feedback proxy): {html.escape(_accuracy_text(report))}</li>
        <li>Average response time: {html.escape(_response_time_text(report))}</li>
        <li>Token usage: {report.input_tokens:,} input / {report.output_tokens:,} output</li>
        <li>Estimated token cost: {cost_text}</li>
      </ul>
      <p style="margin-top:24px;color:#596675;font-size:12px">
        Accuracy uses approved replies divided by approved, edited, and rejected feedback.
        Token cost uses configured Groq rates; unpriced providers are reported as unavailable.
      </p>
    </main>
  </body>
</html>"""


def queue_report_email(
    report: DailyReport,
    *,
    session_factory: SessionFactory = SessionLocal,
) -> tuple[str, str]:
    recipient = parseaddr(settings.report_recipient.strip())[1].strip()
    if not recipient or "@" not in recipient:
        raise ValueError("REPORT_RECIPIENT must be configured with a valid email address.")
    sender = parseaddr(settings.email_address)[1].strip()
    if not sender or "@" not in sender:
        raise ValueError("EMAIL_ADDRESS must be configured with a valid sender address.")

    message_id = _report_message_id(report.report_date, sender.rsplit("@", 1)[1])
    payload = {
        "from": sender,
        "to": recipient,
        "subject": f"{REPORT_SUBJECT_PREFIX} — {report.report_date.isoformat()}",
        "message_id": message_id,
        "body": render_text_report(report),
        "html_body": render_html_report(report),
    }
    db = session_factory()
    try:
        item = enqueue_outbox(
            db,
            kind="email",
            destination=recipient,
            idempotency_key=f"daily-management-report:{report.report_date.isoformat()}",
            payload=payload,
        )
        item_id = item.id
        db.commit()
    finally:
        db.close()

    process_outbox_item(item_id, session_factory=session_factory)
    status_db = session_factory()
    try:
        item = status_db.get(Outbox, item_id)
        if item is None:
            raise RuntimeError("The daily report outbox item disappeared.")
        return item_id, item.status
    finally:
        status_db.close()


def _accuracy_text(report: DailyReport) -> str:
    if report.ai_accuracy_percent is None:
        return "not enough feedback yet"
    counts = dict(report.feedback_counts)
    return (
        f"{report.ai_accuracy_percent:.1f}% "
        f"({counts.get('approved', 0)} approved, "
        f"{counts.get('edited', 0)} edited, "
        f"{counts.get('rejected', 0)} rejected)"
    )


def _response_time_text(report: DailyReport) -> str:
    if report.average_response_seconds is None:
        return "not available (no completed responses)"
    return f"{report.average_response_seconds:.2f} seconds"


def _token_cost_text(report: DailyReport) -> str:
    if report.token_cost_usd is None:
        providers = ", ".join(report.unpriced_providers)
        return f"not available (pricing not configured for {providers})"
    return f"${report.token_cost_usd:.6f} USD"


def _utc_day_bounds(report_date: date) -> tuple[datetime, datetime]:
    start = datetime.combine(report_date, datetime_time.min, tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    return start.replace(tzinfo=None), end.replace(tzinfo=None)


def _as_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _report_message_id(report_date: date, sender_domain: str) -> str:
    return f"<cadral-daily-{report_date.isoformat()}@{sender_domain}>"


def _next_run_at(now: datetime, hour_utc: int) -> datetime:
    if not 0 <= hour_utc <= 23:
        raise ValueError("REPORT_HOUR_UTC must be between 0 and 23.")
    utc_now = now.astimezone(timezone.utc)
    next_run = datetime.combine(
        utc_now.date(),
        datetime_time(hour=hour_utc),
        tzinfo=timezone.utc,
    )
    if next_run <= utc_now:
        next_run += timedelta(days=1)
    return next_run


def run_daily_loop(
    *,
    session_factory: SessionFactory = SessionLocal,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    next_run = _next_run_at(datetime.now(timezone.utc), settings.report_hour_utc)
    LOGGER.info("Daily report scheduler will next run at %s.", next_run.isoformat())
    while True:
        sleep(max(0.0, (next_run - datetime.now(timezone.utc)).total_seconds()))
        report_date = next_run.date() - timedelta(days=1)
        _send_report(report_date, session_factory=session_factory)
        next_run += timedelta(days=1)


def _send_report(
    report_date: date,
    *,
    session_factory: SessionFactory = SessionLocal,
) -> tuple[str, str]:
    db = session_factory()
    try:
        report = build_daily_report(db, report_date)
    finally:
        db.close()
    return queue_report_email(report, session_factory=session_factory)


def _parse_report_date(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Date must use YYYY-MM-DD format.") from error
    if parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("Date must use YYYY-MM-DD format.")
    return parsed


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build and email a daily management report.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--date", type=_parse_report_date, help="Report date in UTC (YYYY-MM-DD).")
    mode.add_argument("--loop", action="store_true", help="Send once daily at REPORT_HOUR_UTC.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the report without queuing or sending email.",
    )
    args = parser.parse_args(argv)
    if args.loop and args.dry_run:
        parser.error("--dry-run cannot be combined with --loop.")

    initialize_database()
    if args.loop:
        try:
            run_daily_loop()
        except KeyboardInterrupt:
            LOGGER.info("Daily report scheduler stopped.")
        return 0

    report_date = args.date or (datetime.now(timezone.utc).date() - timedelta(days=1))
    db = SessionLocal()
    try:
        report = build_daily_report(db, report_date)
    finally:
        db.close()
    if args.dry_run:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(render_text_report(report))
        return 0

    try:
        item_id, status = queue_report_email(report)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(f"Report {report_date.isoformat()} outbox item {item_id}: {status}.")
    return 1 if status == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
