import hashlib
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any

from backend.config import settings


SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
SMTP_TIMEOUT_SECONDS = 20


class EmailDeliveryError(RuntimeError):
    def __init__(self, code: str, *, retryable: bool) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable


def build_reply_payload(
    *,
    sender: str,
    subject: str,
    original_message_id: str,
    assistant_message_id: str,
    reply: dict[str, Any],
) -> dict[str, str]:
    from_address = parseaddr(settings.email_address)[1].strip()
    if not from_address or "@" not in from_address:
        raise EmailDeliveryError("email_sender_not_configured", retryable=False)

    reply_text = str(reply.get("text", "")).strip()
    if not reply_text:
        raise EmailDeliveryError("empty_chat_reply", retryable=False)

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

    sender_domain = from_address.rsplit("@", 1)[1]
    stable_id = hashlib.sha256(original_message_id.encode("utf-8")).hexdigest()
    reply_subject = (
        subject if subject.lower().startswith("re:") else f"Re: {subject or 'your message'}"
    )
    return {
        "assistant_message_id": assistant_message_id,
        "from": from_address,
        "to": sender,
        "subject": reply_subject,
        "in_reply_to": original_message_id,
        "references": original_message_id,
        "message_id": f"<cadral-{stable_id}@{sender_domain}>",
        "body": reply_text,
    }


def send_email(payload: dict[str, str]) -> None:
    if not settings.email_address or not settings.email_app_password:
        raise EmailDeliveryError("email_credentials_missing", retryable=False)

    message = EmailMessage()
    message["From"] = payload["from"]
    message["To"] = payload["to"]
    message["Subject"] = payload["subject"]
    if payload.get("in_reply_to"):
        message["In-Reply-To"] = payload["in_reply_to"]
    if payload.get("references"):
        message["References"] = payload["references"]
    if payload.get("message_id"):
        message["Message-ID"] = payload["message_id"]
    message.set_content(payload["body"])
    html_body = payload.get("html_body")
    if html_body:
        message.add_alternative(html_body, subtype="html")

    try:
        client = smtplib.SMTP_SSL(
            SMTP_HOST,
            SMTP_PORT,
            timeout=SMTP_TIMEOUT_SECONDS,
            context=ssl.create_default_context(),
        )
    except (OSError, TimeoutError, smtplib.SMTPServerDisconnected) as error:
        raise EmailDeliveryError("smtp_connection_failed", retryable=True) from error

    try:
        client.login(settings.email_address, settings.email_app_password)
        client.send_message(message)
    except smtplib.SMTPResponseException as error:
        retryable = 400 <= error.smtp_code < 500
        code = "smtp_temporary_rejection" if retryable else "smtp_permanent_rejection"
        raise EmailDeliveryError(code, retryable=retryable) from error
    except (OSError, TimeoutError, smtplib.SMTPServerDisconnected) as error:
        raise EmailDeliveryError("smtp_connection_failed", retryable=True) from error
    except smtplib.SMTPException as error:
        raise EmailDeliveryError("smtp_delivery_failed", retryable=False) from error
    finally:
        try:
            client.close()
        except (OSError, smtplib.SMTPException):
            pass
