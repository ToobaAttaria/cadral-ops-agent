import argparse
import email
import hashlib
import imaplib
import logging
import smtplib
import socket
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr
from html.parser import HTMLParser
from typing import Any, TypeVar

from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.agents.memory import ConversationAccessError
from backend.agents.orchestrator import handle_message
from backend.config import settings
from backend.db.database import SessionLocal
from backend.db.models import Message
from backend.llm.client import LLMClientError


LOGGER = logging.getLogger(__name__)
IMAP_HOST = "imap.gmail.com"
SMTP_HOST = "smtp.gmail.com"
IMAP_PORT = 993
SMTP_PORT = 465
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
    pending_human: int = 0
    deferred: int = 0
    failed: int = 0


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
        except smtplib.SMTPResponseException as error:
            if not 400 <= error.smtp_code < 500 or attempt == MAX_RETRIES - 1:
                raise EmailPollError(f"{operation_name} failed") from None
            LOGGER.warning(
                "%s received a transient SMTP response; retrying (%s/%s)",
                operation_name,
                attempt + 1,
                MAX_RETRIES,
            )
            sleep(2**attempt)
        except (
            OSError,
            TimeoutError,
            ConnectionError,
            imaplib.IMAP4.abort,
            smtplib.SMTPServerDisconnected,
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


def _set_delivery_status(
    message_id: str,
    delivery_status: str,
    session_factory: SessionFactory,
) -> None:
    db = session_factory()
    try:
        message = db.get(Message, message_id)
        if message is None or message.role != "assistant" or message.channel != "email":
            raise EmailPollError("Stored email reply was not found")
        message.delivery_status = delivery_status
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise EmailPollError("Could not update email reply delivery status") from None
    finally:
        db.close()


def _claim_delivery(message_id: str, session_factory: SessionFactory) -> str:
    db = session_factory()
    try:
        result = db.execute(
            update(Message)
            .where(
                Message.id == message_id,
                Message.role == "assistant",
                Message.channel == "email",
                Message.delivery_status == "pending",
            )
            .values(delivery_status="sending")
        )
        db.commit()
        if result.rowcount == 1:
            return "claimed"
        message = db.get(Message, message_id)
        if message is None or message.role != "assistant" or message.channel != "email":
            raise EmailPollError("Stored email reply was not found")
        return message.delivery_status
    except SQLAlchemyError:
        db.rollback()
        raise EmailPollError("Could not claim email reply delivery") from None
    finally:
        db.close()


def _outbound_message(
    *,
    sender: str,
    subject: str,
    original_message_id: str,
    reply: dict[str, Any],
) -> EmailMessage:
    from_address = parseaddr(settings.email_address)[1].strip()
    if not from_address or "@" not in from_address:
        raise EmailPollError("EMAIL_ADDRESS must be a valid email address")

    reply_text = str(reply.get("text", "")).strip()
    if not reply_text:
        raise EmailPollError("Chat pipeline returned an empty reply")
    citations = reply.get("citations", [])
    if isinstance(citations, list) and citations:
        sources = []
        for citation in citations:
            if not isinstance(citation, dict) or not citation.get("source"):
                continue
            source = str(citation["source"])
            page = citation.get("page")
            location = f", page {page}" if page is not None else ""
            sources.append(f"[{citation.get('id', '?')}] {source}{location}")
        if sources:
            reply_text += "\n\nSources:\n" + "\n".join(sources)

    outbound = EmailMessage()
    outbound["From"] = from_address
    outbound["To"] = sender
    outbound["Subject"] = (
        subject if subject.lower().startswith("re:") else f"Re: {subject or 'your message'}"
    )
    outbound["In-Reply-To"] = original_message_id
    outbound["References"] = original_message_id
    sender_domain = from_address.rsplit("@", 1)[1]
    stable_id = hashlib.sha256(original_message_id.encode("utf-8")).hexdigest()
    outbound["Message-ID"] = f"<cadral-{stable_id}@{sender_domain}>"
    outbound.set_content(reply_text)
    return outbound


def _send_reply(
    message: EmailMessage,
    *,
    smtp_factory: Callable[..., smtplib.SMTP_SSL],
    sleep: Callable[[float], None],
) -> None:
    client = _retry(
        lambda: smtp_factory(
            SMTP_HOST,
            SMTP_PORT,
            timeout=NETWORK_TIMEOUT_SECONDS,
            context=ssl.create_default_context(),
        ),
        "SMTP connection",
        sleep,
    )
    try:
        _retry(
            lambda: client.login(settings.email_address, settings.email_app_password),
            "SMTP login",
            sleep,
        )
        _retry(lambda: client.send_message(message), "SMTP send", sleep)
    finally:
        try:
            client.close()
        except (OSError, smtplib.SMTPException):
            LOGGER.warning("SMTP connection close failed")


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
    smtp_factory: Callable[..., smtplib.SMTP_SSL],
    sleep: Callable[[float], None],
) -> str:
    message_id, sender, subject, body = _parse_email(
        _fetch_raw_message(client, uid, sleep)
    )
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
        _set_delivery_status(assistant_id, "pending", session_factory)
        _mark_seen(client, uid, sleep)
        return "pending_human"
    if status not in {"success", "fallback"}:
        raise EmailPollError("Chat pipeline returned an unsupported reply status")

    outbound = _outbound_message(
        sender=sender,
        subject=subject,
        original_message_id=message_id,
        reply=reply,
    )
    delivery_status = _claim_delivery(assistant_id, session_factory)
    if delivery_status == "sent":
        _mark_seen(client, uid, sleep)
        return "already_sent"
    if delivery_status == "sending":
        return "deferred"
    if delivery_status != "claimed":
        raise EmailPollError("Stored email reply is not pending delivery")

    try:
        _send_reply(outbound, smtp_factory=smtp_factory, sleep=sleep)
    except EmailPollError:
        _set_delivery_status(assistant_id, "pending", session_factory)
        raise
    _set_delivery_status(assistant_id, "sent", session_factory)
    _mark_seen(client, uid, sleep)
    return "sent"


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
    smtp_factory: Callable[..., smtplib.SMTP_SSL] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> PollSummary:
    if not settings.email_address or not settings.email_app_password:
        raise EmailPollError("EMAIL_ADDRESS and EMAIL_APP_PASSWORD must be configured")

    handler = chat_handler or handle_message
    db_factory = session_factory or SessionLocal
    imap_constructor = imap_factory or imaplib.IMAP4_SSL
    smtp_constructor = smtp_factory or smtplib.SMTP_SSL
    client = _retry(
        lambda: imap_constructor(
            IMAP_HOST,
            IMAP_PORT,
            timeout=NETWORK_TIMEOUT_SECONDS,
        ),
        "IMAP connection",
        sleep,
    )
    received = sent = pending_human = deferred = failed = 0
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
                    smtp_factory=smtp_constructor,
                    sleep=sleep,
                )
            except EmailPollError as error:
                failed += 1
                LOGGER.error("Inbound email processing failed: %s", error)
                continue
            if outcome == "sent":
                sent += 1
            elif outcome == "pending_human":
                pending_human += 1
            elif outcome == "deferred":
                deferred += 1
    finally:
        _cleanup_imap(client)
    return PollSummary(
        received=received,
        sent=sent,
        pending_human=pending_human,
        deferred=deferred,
        failed=failed,
    )


def _report(summary: PollSummary) -> None:
    print(
        "Email poll: "
        f"{summary.received} received, {summary.sent} sent, "
        f"{summary.pending_human} pending human approval, "
        f"{summary.deferred} deferred, {summary.failed} failed."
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

    if not args.loop:
        try:
            summary = poll_once()
        except EmailPollError as error:
            LOGGER.error("Email poll failed: %s", error)
            return 1
        _report(summary)
        return 1 if summary.failed else 0

    while True:
        try:
            _report(poll_once())
        except EmailPollError as error:
            LOGGER.error("Email poll failed: %s", error)
        time.sleep(args.interval_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
