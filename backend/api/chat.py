import json
import logging
import re
import uuid
from collections.abc import Iterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.responses import StreamingResponse

from backend.agents.memory import ConversationAccessError
from backend.agents.orchestrator import handle_message
from backend.db.database import get_db
from backend.db.models import AgentTrace, Conversation, Message
from backend.outbox import send_alert


LOGGER = logging.getLogger(__name__)
router = APIRouter()
REVIEW_PENDING_STATUSES = {"pending_review", "needs_human"}


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: Literal["web", "webchat", "email"] = "webchat"
    customer_email_or_id: str | None = Field(default=None, max_length=255)
    text: str = Field(min_length=1, max_length=10000)
    conversation_id: str | None = Field(default=None, max_length=36)
    idempotency_key: str | None = Field(default=None, max_length=255)


@router.post("/chat")
def post_chat(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    return _process_chat(payload, db, idempotency_header)


@router.post("/api/v1/chat/stream")
def stream_chat(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
) -> StreamingResponse:
    result = _process_chat(payload, db, idempotency_header)
    return StreamingResponse(
        _stream_reply(result),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/api/v1/chat/{conversation_id}/replies")
def get_queued_web_replies(
    conversation_id: str,
    db: Session = Depends(get_db),
) -> dict[str, list[dict[str, Any]]]:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or conversation.channel not in {"web", "webchat"}:
        raise HTTPException(status_code=404, detail="Web conversation was not found.")

    messages = list(
        db.scalars(
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.role == "assistant",
                Message.delivery_status == "queued",
            )
            .order_by(Message.created_at, Message.id)
            .limit(50)
        )
    )
    return {
        "items": [
            {
                "id": message.id,
                "text": message.content,
                "status": message.delivery_status,
                "citations": _citations_for_message(db, message),
            }
            for message in messages
        ]
    }


@router.post("/api/v1/chat/{conversation_id}/replies/{message_id}/ack")
def acknowledge_web_reply(
    conversation_id: str,
    message_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or conversation.channel not in {"web", "webchat"}:
        raise HTTPException(status_code=404, detail="Web conversation was not found.")

    message = db.scalar(
        select(Message).where(
            Message.id == message_id,
            Message.conversation_id == conversation_id,
            Message.role == "assistant",
        )
    )
    if message is None:
        raise HTTPException(status_code=404, detail="Reply was not found.")
    if message.delivery_status == "sent":
        return {
            "message_id": message.id,
            "delivery_status": "sent",
            "idempotent": True,
        }
    if message.delivery_status != "queued":
        raise HTTPException(
            status_code=409,
            detail="Reply is not queued for web delivery.",
        )

    message.delivery_status = "sent"
    db.commit()
    return {
        "message_id": message.id,
        "delivery_status": "sent",
        "idempotent": False,
    }


def _process_chat(
    payload: ChatRequest,
    db: Session,
    idempotency_header: str | None,
) -> dict[str, Any]:
    if (
        payload.idempotency_key
        and idempotency_header
        and payload.idempotency_key != idempotency_header
    ):
        raise HTTPException(
            status_code=422,
            detail="Body and Idempotency-Key header values must match.",
        )
    try:
        result = handle_message(
            channel=payload.channel,
            customer_email_or_id=payload.customer_email_or_id,
            text=payload.text,
            conversation_id=payload.conversation_id,
            session=db,
            idempotency_key=payload.idempotency_key or idempotency_header,
        )
        if result["reply"].get("status") in REVIEW_PENDING_STATUSES:
            result = {
                **result,
                "reply": {
                    **result["reply"],
                    "status": "pending_review",
                    "text": (
                        "Your message is awaiting review. We'll share a reply "
                        "here once it is approved."
                    ),
                    "citations": [],
                },
            }
        return result
    except ConversationAccessError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        LOGGER.error(
            "Chat request failed because of a database error (%s).",
            type(error).__name__,
        )
        send_alert(
            "api_failure",
            {"component": "chat_api", "error_type": type(error).__name__},
            idempotency_key=f"api-failure:{uuid.uuid4()}",
        )
        raise HTTPException(
            status_code=503,
            detail="The chat request could not be saved.",
        ) from error
    except Exception as error:
        LOGGER.error("Chat request failed (%s).", type(error).__name__)
        send_alert(
            "api_failure",
            {"component": "chat_api", "error_type": type(error).__name__},
            idempotency_key=f"api-failure:{uuid.uuid4()}",
        )
        raise HTTPException(
            status_code=500,
            detail="The chat request could not be completed.",
        ) from error


def _stream_reply(result: dict[str, Any]) -> Iterator[str]:
    reply = result["reply"]
    text = str(reply["text"])
    is_review_pending = reply.get("status") in REVIEW_PENDING_STATUSES
    if not is_review_pending:
        for token in re.findall(r"\S+\s*|\s+", text):
            yield _sse_event("token", {"token": token})
    yield _sse_event(
        "done",
        {
            "conversation_id": result["conversation_id"],
            "message_id": result["message_id"],
            "status": (
                "pending_review"
                if is_review_pending
                else reply.get("status", "success")
            ),
            "citations": reply.get("citations", []),
        },
    )


def _citations_for_message(
    db: Session,
    message: Message,
) -> list[dict[str, Any]]:
    prefix, separator, source_message_id = (
        message.idempotency_key or ""
    ).partition(":")
    if prefix != "assistant" or not separator or not source_message_id:
        return []
    citations_json = db.scalar(
        select(AgentTrace.citations_json)
        .where(
            AgentTrace.message_id == source_message_id,
            AgentTrace.specialist != "router",
            AgentTrace.citations_json.is_not(None),
        )
        .order_by(AgentTrace.created_at.desc(), AgentTrace.id.desc())
        .limit(1)
    )
    if not citations_json:
        return []
    try:
        citations = json.loads(citations_json)
    except (json.JSONDecodeError, TypeError):
        LOGGER.warning("Stored web reply citations could not be decoded.")
        return []
    return citations if isinstance(citations, list) else []


def _sse_event(event: str, data: dict[str, Any]) -> str:
    return (
        f"event: {event}\n"
        f"data: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}\n\n"
    )
