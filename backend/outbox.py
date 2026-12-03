import json
import logging
import math
import uuid
from datetime import timedelta
from typing import Any, Callable

import httpx
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from backend.channels.email_delivery import EmailDeliveryError, send_email
from backend.config import settings
from backend.db.database import SessionLocal
from backend.db.models import Message, Outbox, utc_now
from backend.llm.client import LLMClientError


LOGGER = logging.getLogger(__name__)
SLACK_TIMEOUT_SECONDS = 4.0
OUTBOX_LEASE_SECONDS = 60
MAX_BATCH_SIZE = 100
SessionFactory = Callable[[], Session]


class _WebhookUrlRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        webhook_url = settings.slack_webhook_url
        if webhook_url:
            message = record.getMessage()
            if webhook_url in message:
                record.msg = message.replace(webhook_url, "[redacted Slack webhook]")
                record.args = ()
        return True


_webhook_redaction_filter = _WebhookUrlRedactionFilter()
logging.getLogger("httpx").addFilter(_webhook_redaction_filter)
logging.getLogger("httpcore").addFilter(_webhook_redaction_filter)


class OutboxDeliveryError(RuntimeError):
    def __init__(self, code: str, *, retryable: bool) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable


class OutboxStorageError(RuntimeError):
    pass


def enqueue_outbox(
    db: Session,
    *,
    kind: str,
    payload: dict[str, Any],
    idempotency_key: str,
    destination: str | None = None,
) -> Outbox:
    existing = db.scalar(
        select(Outbox).where(Outbox.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing

    now = utc_now()
    item = Outbox(
        id=str(uuid.uuid4()),
        kind=kind,
        destination=destination,
        payload_json=json.dumps(payload, ensure_ascii=False),
        status="pending",
        attempt_count=0,
        max_attempts=max(1, settings.outbox_max_attempts),
        idempotency_key=idempotency_key,
        next_attempt_at=now,
        created_at=now,
        updated_at=now,
    )
    try:
        with db.begin_nested():
            db.add(item)
            db.flush()
    except IntegrityError:
        existing = db.scalar(
            select(Outbox).where(Outbox.idempotency_key == idempotency_key)
        )
        if existing is None:
            raise
        return existing
    return item


def queue_failed_llm_call(
    *,
    provider: str,
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    tool_choice: str | dict[str, Any] | None,
    temperature: float | None,
    max_tokens: int | None,
) -> str | None:
    db = SessionLocal()
    key = f"llm-retry:{uuid.uuid4()}"
    try:
        item = enqueue_outbox(
            db,
            kind="llm_retry",
            destination=provider,
            idempotency_key=key,
            payload={
                "provider": provider,
                "model": model,
                "messages": messages,
                "tools": tools,
                "tool_choice": tool_choice,
                "temperature": temperature,
                "max_tokens": max_tokens,
            },
        )
        db.commit()
        return item.id
    except SQLAlchemyError as error:
        db.rollback()
        LOGGER.warning(
            "Could not persist failed LLM request (%s).",
            type(error).__name__,
        )
        return None
    finally:
        db.close()


def send_alert(
    event: str,
    details: dict[str, Any],
    *,
    idempotency_key: str,
    session: Session | None = None,
    deliver: bool = True,
    session_factory: SessionFactory | None = None,
) -> str | None:
    owns_session = session is None
    db = session or SessionLocal()
    try:
        item = enqueue_outbox(
            db,
            kind="slack_alert",
            destination="slack",
            idempotency_key=idempotency_key,
            payload={
                "event": event,
                "details": details,
                "text": _format_alert(event, details),
            },
        )
        if owns_session or deliver:
            db.commit()
        else:
            db.flush()
        item_id = item.id
    except SQLAlchemyError as error:
        if owns_session or deliver:
            db.rollback()
            LOGGER.warning(
                "Could not persist %s alert (%s).",
                event,
                type(error).__name__,
            )
            return None
        raise
    finally:
        if owns_session:
            db.close()

    if deliver:
        process_outbox_item(item_id, session_factory=session_factory)
    return item_id


def process_outbox_item(
    item_id: str,
    *,
    session_factory: SessionFactory | None = None,
) -> bool:
    factory = session_factory or SessionLocal
    db = factory()
    try:
        item = db.get(Outbox, item_id)
        if item is None or item.status != "pending":
            return False
        kind = item.kind
        try:
            payload = _decode_payload(item.payload_json)
        except (json.JSONDecodeError, TypeError, ValueError):
            item.status = "failed"
            item.last_error = "invalid_outbox_payload"
            item.next_attempt_at = None
            item.updated_at = utc_now()
            db.commit()
            LOGGER.warning("Outbox item has an invalid payload.")
            return False
        now = utc_now()
        exhausted = db.execute(
            update(Outbox)
            .where(
                Outbox.id == item_id,
                Outbox.status == "pending",
                Outbox.attempt_count >= Outbox.max_attempts,
                or_(Outbox.lease_until.is_(None), Outbox.lease_until <= now),
            )
            .values(
                status="failed",
                last_error="max_attempts_exhausted",
                lease_until=None,
                next_attempt_at=None,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if exhausted.rowcount == 1:
            if kind == "email_reply":
                _set_email_status(db, payload.get("assistant_message_id"), "failed")
            db.commit()
            LOGGER.warning("Outbox item failed after its maximum attempts.")
            return False

        configuration_error = _configuration_error(kind, payload)
        if configuration_error is not None:
            code = configuration_error
            _defer_unconfigured(db, item, code)
            LOGGER.warning("Outbox item remains pending: %s.", code)
            return False

        claim = db.execute(
            update(Outbox)
            .where(
                Outbox.id == item_id,
                Outbox.status == "pending",
                Outbox.attempt_count < Outbox.max_attempts,
                or_(Outbox.next_attempt_at.is_(None), Outbox.next_attempt_at <= now),
                or_(Outbox.lease_until.is_(None), Outbox.lease_until <= now),
            )
            .values(
                attempt_count=Outbox.attempt_count + 1,
                lease_until=now + timedelta(seconds=OUTBOX_LEASE_SECONDS),
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if claim.rowcount != 1:
            return False
        db.commit()
        claimed_item = db.get(Outbox, item_id)
        if claimed_item is None:
            return False
        db.refresh(claimed_item)
        kind = claimed_item.kind
        attempt_count = claimed_item.attempt_count
        max_attempts = claimed_item.max_attempts
        if kind == "email_reply":
            _set_email_status(db, payload.get("assistant_message_id"), "sending")
        db.commit()
    except SQLAlchemyError as error:
        db.rollback()
        LOGGER.warning(
            "Could not claim outbox item (%s).",
            type(error).__name__,
        )
        return False
    finally:
        db.close()

    try:
        result = _deliver(kind, payload)
    except OutboxDeliveryError as error:
        _record_failure(
            item_id,
            kind=kind,
            payload=payload,
            attempt_count=attempt_count,
            max_attempts=max_attempts,
            code=error.code,
            retryable=error.retryable,
            session_factory=factory,
        )
        return False
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        _record_failure(
            item_id,
            kind=kind,
            payload=payload,
            attempt_count=attempt_count,
            max_attempts=max_attempts,
            code="invalid_outbox_payload",
            retryable=False,
            session_factory=factory,
        )
        LOGGER.warning("Outbox payload is invalid (%s).", type(error).__name__)
        return False

    db = factory()
    try:
        item = db.get(Outbox, item_id)
        if item is None:
            return False
        item.status = "sent"
        item.last_error = None
        item.lease_until = None
        item.next_attempt_at = None
        item.result_json = json.dumps(result, ensure_ascii=False) if result else None
        item.updated_at = utc_now()
        if kind == "email_reply":
            _set_email_status(db, payload.get("assistant_message_id"), "sent")
        db.commit()
        return True
    except SQLAlchemyError as error:
        db.rollback()
        LOGGER.warning(
            "Could not record outbox delivery (%s).",
            type(error).__name__,
        )
        return False
    finally:
        db.close()


def run_outbox_once(
    *,
    session_factory: SessionFactory | None = None,
    limit: int = MAX_BATCH_SIZE,
) -> dict[str, int]:
    factory = session_factory or SessionLocal
    db = factory()
    try:
        now = utc_now()
        exhausted_ids = list(
            db.scalars(
                select(Outbox.id).where(
                    Outbox.status == "pending",
                    Outbox.attempt_count >= Outbox.max_attempts,
                    or_(Outbox.lease_until.is_(None), Outbox.lease_until <= now),
                )
            )
        )
        item_ids = list(
            db.scalars(
                select(Outbox.id)
                .where(
                    Outbox.status == "pending",
                    Outbox.attempt_count < Outbox.max_attempts,
                    or_(
                        Outbox.next_attempt_at.is_(None),
                        Outbox.next_attempt_at <= now,
                    ),
                    or_(Outbox.lease_until.is_(None), Outbox.lease_until <= now),
                )
                .order_by(Outbox.created_at)
                .limit(limit)
            )
        )
    except SQLAlchemyError as error:
        raise OutboxStorageError(
            f"Could not load due outbox items ({type(error).__name__})."
        ) from error
    finally:
        db.close()

    sent = 0
    for item_id in exhausted_ids:
        process_outbox_item(item_id, session_factory=factory)
    for item_id in item_ids:
        sent += int(process_outbox_item(item_id, session_factory=factory))

    db = factory()
    try:
        pending = db.query(Outbox).filter(Outbox.status == "pending").count()
        failed = db.query(Outbox).filter(Outbox.status == "failed").count()
    except SQLAlchemyError as error:
        raise OutboxStorageError(
            f"Could not count outbox items ({type(error).__name__})."
        ) from error
    finally:
        db.close()
    return {
        "processed": len(item_ids) + len(exhausted_ids),
        "sent": sent,
        "pending": pending,
        "failed": failed,
    }


def _deliver(kind: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    if kind == "slack_alert":
        _send_slack_alert(payload)
        return None
    if kind in {"email_reply", "email"}:
        try:
            send_email(payload)
        except EmailDeliveryError as error:
            raise OutboxDeliveryError(error.code, retryable=error.retryable) from error
        return None
    if kind == "llm_retry":
        return _retry_llm_call(payload)
    raise OutboxDeliveryError("unsupported_outbox_kind", retryable=False)


def _send_slack_alert(payload: dict[str, Any]) -> None:
    webhook_url = settings.slack_webhook_url
    if not webhook_url:
        raise OutboxDeliveryError("slack_webhook_not_configured", retryable=True)
    try:
        response = httpx.post(
            webhook_url,
            json={"text": payload["text"]},
            timeout=SLACK_TIMEOUT_SECONDS,
        )
    except httpx.TimeoutException as error:
        raise OutboxDeliveryError("slack_timeout", retryable=True) from error
    except httpx.RequestError as error:
        raise OutboxDeliveryError("slack_connection_failed", retryable=True) from error
    except httpx.InvalidURL as error:
        raise OutboxDeliveryError("slack_invalid_webhook", retryable=False) from error
    if response.status_code == 429 or response.status_code >= 500:
        raise OutboxDeliveryError(
            f"slack_http_{response.status_code}",
            retryable=True,
        )
    if not response.is_success:
        raise OutboxDeliveryError(
            f"slack_http_{response.status_code}",
            retryable=False,
        )


def _retry_llm_call(payload: dict[str, Any]) -> dict[str, Any]:
    from backend.llm.client import LLMClient

    try:
        response = LLMClient(
            provider=payload["provider"],
            model=payload["model"],
            queue_failed_calls=False,
            max_retries=0,
        ).generate(
            payload["messages"],
            tools=payload.get("tools"),
            tool_choice=payload.get("tool_choice"),
            temperature=payload.get("temperature"),
            max_tokens=payload.get("max_tokens"),
        )
    except LLMClientError as error:
        raise OutboxDeliveryError("llm_retry_failed", retryable=True) from error
    return {
        "text": response.text,
        "tokens": response.tokens.as_dict(),
        "latency_ms": response.latency_ms,
        "tool_calls": [
            {"id": call.id, "name": call.name, "arguments": call.arguments}
            for call in response.tool_calls
        ],
        "provider": response.provider,
        "model": response.model,
    }


def _record_failure(
    item_id: str,
    *,
    kind: str,
    payload: dict[str, Any],
    attempt_count: int,
    max_attempts: int,
    code: str,
    retryable: bool,
    session_factory: SessionFactory,
) -> None:
    should_retry = retryable and attempt_count < max_attempts
    db = session_factory()
    try:
        item = db.get(Outbox, item_id)
        if item is None:
            return
        now = utc_now()
        item.status = "pending" if should_retry else "failed"
        item.last_error = code[:120]
        item.lease_until = None
        item.next_attempt_at = (
            now + timedelta(seconds=_retry_delay(attempt_count))
            if should_retry
            else None
        )
        item.updated_at = now
        if kind == "email_reply":
            _set_email_status(
                db,
                payload.get("assistant_message_id"),
                "queued" if should_retry else "failed",
            )
        db.commit()
    except SQLAlchemyError as error:
        db.rollback()
        LOGGER.warning(
            "Could not record outbox failure (%s).",
            type(error).__name__,
        )
        return
    finally:
        db.close()

    LOGGER.warning(
        "Outbox delivery failed for %s (%s); status=%s.",
        kind,
        code,
        "pending" if should_retry else "failed",
    )
    if kind in {"email", "email_reply", "llm_retry"}:
        event = "smtp_failure" if kind in {"email", "email_reply"} else "llm_failure"
        send_alert(
            event,
            {"component": kind, "error_code": code},
            idempotency_key=f"{event}:{item_id}:{attempt_count}",
        )


def _set_email_status(db: Session, message_id: Any, status: str) -> None:
    if not isinstance(message_id, str):
        return
    message = db.get(Message, message_id)
    if message is not None and message.role == "assistant" and message.channel == "email":
        message.delivery_status = status


def _decode_payload(payload_json: str | None) -> dict[str, Any]:
    value = json.loads(payload_json or "{}")
    if not isinstance(value, dict):
        raise ValueError("Outbox payload must be an object.")
    return value


def _configuration_error(kind: str, payload: dict[str, Any]) -> str | None:
    if kind == "slack_alert" and not settings.slack_webhook_url:
        return "slack_webhook_not_configured"
    if kind == "email_reply" and (
        not settings.email_address or not settings.email_app_password
    ):
        return "email_credentials_missing"
    if kind == "email" and (
        not settings.email_address or not settings.email_app_password
    ):
        return "email_credentials_missing"
    if kind == "email" and not payload.get("to"):
        return "email_recipient_missing"
    if kind == "llm_retry":
        provider = str(payload.get("provider", settings.llm_provider)).lower()
        if provider == "groq" and not (settings.groq_api_key or settings.llm_api_key):
            return "llm_credentials_missing"
        if provider == "gemini" and not settings.gemini_api_key:
            return "llm_credentials_missing"
    return None


def _defer_unconfigured(db: Session, item: Outbox, code: str) -> None:
    item.next_attempt_at = utc_now() + timedelta(
        seconds=max(30.0, settings.outbox_max_delay_seconds)
    )
    item.last_error = code
    item.updated_at = utc_now()
    db.commit()


def _retry_delay(attempt_count: int) -> float:
    base = max(0.1, settings.outbox_base_delay_seconds)
    maximum = max(base, settings.outbox_max_delay_seconds)
    return min(base * math.pow(2, max(0, attempt_count - 1)), maximum)


def _format_alert(event: str, details: dict[str, Any]) -> str:
    if event == "escalation":
        return (
            "Cadral escalation\n"
            f"Customer: {details.get('customer', 'unknown')}\n"
            f"Channel: {details.get('channel', 'unknown')}\n"
            f"Summary: {details.get('summary', 'No summary provided')}\n"
            f"Conversation: {details.get('conversation_id', 'unknown')}"
        )
    return (
        f"Cadral system error: {event}\n"
        f"Component: {details.get('component', 'unknown')}\n"
        f"Error: {details.get('error_code', details.get('error_type', 'unknown'))}"
    )
