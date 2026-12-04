import argparse
import email
import hashlib
import imaplib
import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from email import policy
from email.utils import parseaddr
from html.parser import HTMLParser
from typing import Any, TypeVar

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.agents.memory import ConversationAccessError
from backend.agents.orchestrator import handle_message
from backend.channels.email_delivery import EmailDeliveryError, build_reply_payload
from backend.config import settings
from backend.db.database import SessionLocal, initialize_database
from backend.db.models import Message, Outbox
from backend.llm.client import LLMClientError
from backend.outbox import enqueue_outbox, process_outbox_item, send_alert


LOGGER = logging.getLogger(__name__)
IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
NETWORK_TIMEOUT_SECONDS = 30
MAX_RETRIES = 3
MAX_EMAIL_BODY_CHARS = 10000

T = TypeVar("T")
SessionFactory = Callable[[], Session]
ChatHandler = Callable[..., dict[str, Any]]


class EmailPollError(RuntimeError):
    pass


@dataclass(frozen=True)
class PollSummary:
    received: int = 0
    sent: int = 0
    queued: int = 0
    pending_human: int = 0
    deferred: int = 0
    failed: int = 0
    skipped: int = 0


class _HTMLTextParser(HTMLParser):
    _BLOCK_TAGS = {"br", "div", "li", "p", "section", "tr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, _attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._ignored_depth += 1
        elif self._ignored_depth == 0 and tag in self._BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._ignored_depth:
            self._ignored_depth -= 1
        elif self._ignored_depth == 0 and tag in self._BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._ignored_depth == 0:
            self.parts.append(data)


def _retry(operation: Callable[[], T], operation_name: str, sleep: Callable[[float], None]) -> T:
    for attempt in range(MAX_RETRIES):
        try:
            return operation()
        except (
            OSError,
            TimeoutError,
            ConnectionError,
            imaplib.IMAP4.abort,
        ):
            if attempt == MAX_RETRIES - 1:
                raise EmailPollError(f"{operation_name} failed after retries") from None
            LOGGER.warning(
                "%s encountered a transient failure; retrying (%s/%s)",
                operation_name,
                attempt + 1,
                MAX_RETRIES,
            )
            sleep(2**attempt)
    raise EmailPollError(f"{operation_name} failed after retries")


def _require_imap_ok(
    result: tuple[str | bytes, list[object]],
    operation_name: str,
) -> list[object]:
    status, data = result
    if status not in {"OK", b"OK"}:
        raise EmailPollError(f"IMAP {operation_name} failed")
    return data


def _retry_imap(
    operation: Callable[[], T],
    operation_name: str,
    sleep: Callable[[float], None],
) -> T:
    try:
        return _retry(operation, f"IMAP {operation_name}", sleep)
    except imaplib.IMAP4.error:
        raise EmailPollError(f"IMAP {operation_name} failed") from None


def _decode_part(part: email.message.Message) -> str:
    payload = part.get_payload(decode=True)
    if payload is None:
        content = part.get_payload()
        return content if isinstance(content, str) else ""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("utf-8", errors="replace")


def _extract_body(message: email.message.Message) -> str:
    parts = [
        part
        for part in message.walk()
        if part.get_content_disposition() != "attachment"
    ]
    for part in parts:
        if part.get_content_type() == "text/plain":
            body = _decode_part(part).strip()
            if body:
                return body
    for part in parts:
        if part.get_content_type() == "text/html":
            parser = _HTMLTextParser()
            parser.feed(_decode_part(part))
            body = "".join(parser.parts).strip()
            if body:
                return body
    return ""


def _parse_email(raw_message: bytes) -> tuple[str, str, str, str]:
    message = email.message_from_bytes(raw_message, policy=policy.default)
    message_id = str(message.get("Message-ID", "")).strip()
    sender = parseaddr(str(message.get("From", "")))[1].strip()
    subject = str(message.get("Subject", "")).strip()
    body = _extract_body(message)

    if not message_id or len(message_id) > 255:
        raise EmailPollError("Inbound email has no valid Message-ID")
    if not sender or "@" not in sender:
        raise EmailPollError("Inbound email has no valid sender address")
    if not body:
        raise EmailPollError("Inbound email has no readable text body")
    if len(body) > MAX_EMAIL_BODY_CHARS:
        raise EmailPollError("Inbound email body exceeds the 10000-character limit")
    return message_id, sender, subject, body


AUTOMATED_SENDER_MARKERS = (
    "noreply",
    "no-reply",
    "no_reply",
    "donotreply",
    "do-not-reply",
    "do_not_reply",
    "mailer-daemon",
    "postmaster",
)
BULK_PRECEDENCE_VALUES = {"bulk", "list", "junk"}


def _is_automated_email(raw_message: bytes) -> bool:
    message = email.message_from_bytes(raw_message, policy=policy.default)
    sender = parseaddr(str(message.get("From", "")))[1].strip().lower()
    local_part = sender.split("@", 1)[0]
    if any(marker in local_part for marker in AUTOMATED_SENDER_MARKERS):
        return True
    auto_submitted = str(message.get("Auto-Submitted", "")).strip().lower()
    if auto_submitted and auto_submitted != "no":
        return True
    precedence = str(message.get("Precedence", "")).strip().lower()
    if precedence in BULK_PRECEDENCE_VALUES:
        return True
    return any(
        message.get(header) is not None
        for header in ("List-Unsubscribe", "List-Id", "X-Auto-Response-Suppress")
    )


def _fetch_raw_message(
    client: imaplib.IMAP4_SSL,
    uid: str,
    sleep: Callable[[float], None],
) -> bytes:
    data = _retry_imap(
        lambda: _require_imap_ok(
            client.uid("fetch", uid, "(BODY.PEEK[])"),
            "fetch",
        ),
        "fetch",
        sleep,
    )
    for item in data:
        if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes):
            return item[1]
    raise EmailPollError("IMAP fetch returned no message content")


def _store_email_review_context(
    message_id: str,
    *,
    sender: str,
    subject: str,
    original_message_id: str,
    session_factory: SessionFactory,
) -> None:
    db = session_factory()
    try:
        message = db.get(Message, message_id)
        if message is None or message.role != "assistant" or message.channel != "email":
            raise EmailPollError("Stored email reply was not found")
        if message.delivery_status != "pending":
            raise EmailPollError("Email reply is no longer awaiting human review")
        context = json.dumps(
            {
                "sender": sender,
                "subject": subject,
                "original_message_id": original_message_id,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        if (
            message.delivery_context_json is not None
            and message.delivery_context_json != context
        ):
            raise EmailPollError("Stored email review context did not match the inbound message")
        message.delivery_status = "pending"
        message.delivery_context_json = context
        db.commit()
    except EmailPollError:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise EmailPollError("Could not store email review context") from None
    finally:
        db.close()


def _queue_delivery(
    message_id: str,
    payload: dict[str, str],
    session_factory: SessionFactory,
) -> tuple[str | None, str]:
    db = session_factory()
    try:
        message = db.get(Message, message_id)
        if message is None or message.role != "assistant" or message.channel != "email":
            raise EmailPollError("Stored email reply was not found")
        if message.delivery_status in {"sent", "failed"}:
            return None, message.delivery_status
        if message.delivery_status in {"queued", "sending"}:
            key = payload["idempotency_key"]
            item_id = db.scalar(
                select(Outbox.id).where(Outbox.idempotency_key == key)
            )
            if item_id is None:
                raise EmailPollError("Queued email reply has no outbox record")
            return item_id, message.delivery_status
        if message.delivery_status != "pending":
            raise EmailPollError("Stored email reply is not pending delivery")

        item = enqueue_outbox(
            db,
            kind="email_reply",
            destination=payload["to"],
            payload=payload,
            idempotency_key=payload["idempotency_key"],
        )
        message.delivery_status = "queued"
        db.commit()
        return item.id, "queued"
    except SQLAlchemyError:
        db.rollback()
        raise EmailPollError("Could not queue email reply delivery") from None
    finally:
        db.close()


def _mark_seen(
    client: imaplib.IMAP4_SSL,
    uid: str,
    sleep: Callable[[float], None],
) -> None:
    _retry_imap(
        lambda: _require_imap_ok(
            client.uid("store", uid, "+FLAGS", "(\\Seen)"),
            "mark-as-read",
        ),
        "mark-as-read",
        sleep,
    )


def _process_message(
    *,
    client: imaplib.IMAP4_SSL,
    uid: str,
    chat_handler: ChatHandler,
    session_factory: SessionFactory,
    sleep: Callable[[float], None],
) -> str:
    raw_message = _fetch_raw_message(client, uid, sleep)
    if _is_automated_email(raw_message):
        LOGGER.info("Skipping automated or bulk email (uid %s)", uid)
        _mark_seen(client, uid, sleep)
        return "skipped"
    message_id, sender, subject, body = _parse_email(raw_message)
    try:
        result = chat_handler(
            channel="email",
            customer_email_or_id=sender,
            text=body,
            idempotency_key=message_id,
        )
    except (
        ConversationAccessError,
        LookupError,
        ValueError,
        SQLAlchemyError,
        LLMClientError,
    ):
        raise EmailPollError("Chat pipeline failed for inbound email") from None

    reply = result.get("reply")
    if not isinstance(reply, dict):
        raise EmailPollError("Chat pipeline returned an invalid reply")
    status = reply.get("status", "success")
    assistant_id = result.get("message_id")
    if status == "processing":
        return "deferred"
    if not isinstance(assistant_id, str) or not assistant_id:
        raise EmailPollError("Chat pipeline returned no stored reply identifier")
    if status in {"needs_human", "pending_review"}:
        _store_email_review_context(
            assistant_id,
            sender=sender,
            subject=subject,
            original_message_id=message_id,
            session_factory=session_factory,
        )
        _mark_seen(client, uid, sleep)
        return "pending_human"
    if status not in {"success", "fallback"}:
        raise EmailPollError("Chat pipeline returned an unsupported reply status")

    try:
        payload = build_reply_payload(
            sender=sender,
            subject=subject,
            original_message_id=message_id,
            assistant_message_id=assistant_id,
            reply=reply,
        )
    except EmailDeliveryError as error:
        raise EmailPollError("Could not prepare outbound email reply") from error
    payload["idempotency_key"] = (
        "email-reply:"
        + hashlib.sha256(message_id.encode("utf-8")).hexdigest()
    )
    item_id, delivery_status = _queue_delivery(
        assistant_id,
        payload,
        session_factory,
    )
    _mark_seen(client, uid, sleep)
    if delivery_status == "sent":
        return "already_sent"
    if delivery_status == "failed":
        return "failed"
    if item_id is None:
        raise EmailPollError("Queued email reply has no outbox identifier")
    process_outbox_item(item_id, session_factory=session_factory)
    db = session_factory()
    try:
        latest = db.get(Message, assistant_id)
        if latest and latest.delivery_status == "sent":
            return "sent"
        if latest and latest.delivery_status == "failed":
            return "failed"
        return "queued"
    finally:
        db.close()


def _cleanup_imap(client: imaplib.IMAP4_SSL) -> None:
    try:
        client.logout()
    except (imaplib.IMAP4.error, OSError):
        LOGGER.warning("IMAP logout failed")


def poll_once(
    *,
    chat_handler: ChatHandler | None = None,
    session_factory: SessionFactory | None = None,
    imap_factory: Callable[..., imaplib.IMAP4_SSL] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> PollSummary:
    if not settings.email_address or not settings.email_app_password:
        _notify_imap_failure()
        raise EmailPollError("EMAIL_ADDRESS and EMAIL_APP_PASSWORD must be configured")

    handler = chat_handler or handle_message
    db_factory = session_factory or SessionLocal
    imap_constructor = imap_factory or imaplib.IMAP4_SSL
    try:
        client = _retry(
            lambda: imap_constructor(
                IMAP_HOST,
                IMAP_PORT,
                timeout=NETWORK_TIMEOUT_SECONDS,
            ),
            "IMAP connection",
            sleep,
        )
    except EmailPollError:
        _notify_imap_failure()
        raise
    received = sent = queued = pending_human = deferred = failed = skipped = 0
    try:
        _retry_imap(
            lambda: client.login(settings.email_address, settings.email_app_password),
            "login",
            sleep,
        )

        _retry_imap(
            lambda: _require_imap_ok(client.select("INBOX"), "select"),
            "select",
            sleep,
        )
        search_data = _retry_imap(
            lambda: _require_imap_ok(
                client.uid("search", None, "UNSEEN"),
                "search",
            ),
            "search",
            sleep,
        )
        search_result = search_data[0] if search_data else b""
        if isinstance(search_result, bytes):
            unread_uids = [raw_uid.decode("ascii") for raw_uid in search_result.split()]
        elif isinstance(search_result, str):
            unread_uids = search_result.split()
        else:
            raise EmailPollError("IMAP search returned invalid results")
        for uid in unread_uids:
            received += 1
            try:
                outcome = _process_message(
                    client=client,
                    uid=uid,
                    chat_handler=handler,
                    session_factory=db_factory,
                    sleep=sleep,
                )
            except EmailPollError as error:
                failed += 1
                LOGGER.error("Inbound email processing failed: %s", error)
                _notify_imap_failure()
                continue
            if outcome == "sent":
                sent += 1
            elif outcome == "queued":
                queued += 1
            elif outcome == "failed":
                failed += 1
            elif outcome == "pending_human":
                pending_human += 1
            elif outcome == "deferred":
                deferred += 1
            elif outcome == "skipped":
                skipped += 1
    except EmailPollError:
        _notify_imap_failure()
        raise
    finally:
        _cleanup_imap(client)
    return PollSummary(
        received=received,
        sent=sent,
        queued=queued,
        pending_human=pending_human,
        deferred=deferred,
        failed=failed,
        skipped=skipped,
    )


def _report(summary: PollSummary) -> None:
    print(
        "Email poll: "
        f"{summary.received} received, {summary.sent} sent, "
        f"{summary.queued} queued for delivery, "
        f"{summary.pending_human} pending human approval, "
        f"{summary.deferred} deferred, {summary.failed} failed."
    )


def _notify_imap_failure() -> None:
    send_alert(
        "imap_failure",
        {"component": "imap", "error_type": "EmailPollError"},
        idempotency_key=f"imap-failure:{uuid.uuid4()}",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Poll unread Gmail messages for Cadral.")
    parser.add_argument("--loop", action="store_true", help="Poll continuously.")
    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=settings.email_poll_interval_seconds,
        help="Delay between polls when --loop is enabled.",
    )
    args = parser.parse_args(argv)
    if args.interval_seconds < 1:
        parser.error("--interval-seconds must be at least 1")
    try:
        initialize_database()
    except SQLAlchemyError as error:
        LOGGER.error(
            "Email poll database initialization failed (%s).",
            type(error).__name__,
        )
        return 1

    if not args.loop:
        try:
            summary = poll_once()
        except EmailPollError as error:
            LOGGER.error("Email poll failed (%s).", type(error).__name__)
            return 1
        _report(summary)
        return 1 if summary.failed else 0

    while True:
        try:
            _report(poll_once())
        except EmailPollError as error:
            LOGGER.error("Email poll failed (%s).", type(error).__name__)
        time.sleep(args.interval_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
