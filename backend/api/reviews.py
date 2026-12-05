import hashlib
import json
import logging
import uuid
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from backend.auth import require_roles
from backend.channels.email_delivery import EmailDeliveryError, build_reply_payload
from backend.db.database import get_db
from backend.db.models import AgentTrace, Conversation, Feedback, Message, User, utc_now
from backend.outbox import enqueue_outbox


LOGGER = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/messages", tags=["message review"])


class ApproveRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class EditRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    reason: str | None = Field(default=None, max_length=1000)


class RejectRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)


@router.post("/{message_id}/approve")
def approve_message(
    message_id: str,
    request: ApproveRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    reviewer: User = Depends(require_roles("admin", "agent")),
) -> dict[str, Any]:
    return _review_message(
        db=db,
        message_id=message_id,
        reviewer=reviewer,
        action="approved",
        final_text=None,
        reason=request.reason.strip() if request and request.reason else None,
    )


@router.post("/{message_id}/edit")
def edit_message(
    message_id: str,
    request: EditRequest,
    db: Session = Depends(get_db),
    reviewer: User = Depends(require_roles("admin", "agent")),
) -> dict[str, Any]:
    if not request.text.strip():
        raise HTTPException(status_code=422, detail="Edited reply text cannot be blank.")
    return _review_message(
        db=db,
        message_id=message_id,
        reviewer=reviewer,
        action="edited",
        final_text=request.text,
        reason=request.reason.strip() if request.reason else None,
    )


@router.post("/{message_id}/reject")
def reject_message(
    message_id: str,
    request: RejectRequest,
    db: Session = Depends(get_db),
    reviewer: User = Depends(require_roles("admin", "agent")),
) -> dict[str, Any]:
    if not request.reason.strip():
        raise HTTPException(status_code=422, detail="A rejection reason is required.")
    return _review_message(
        db=db,
        message_id=message_id,
        reviewer=reviewer,
        action="rejected",
        final_text=None,
        reason=request.reason.strip(),
    )


def _review_message(
    *,
    db: Session,
    message_id: str,
    reviewer: User,
    action: str,
    final_text: str | None,
    reason: str | None,
) -> dict[str, Any]:
    message = db.scalar(
        select(Message)
        .options(
            joinedload(Message.conversation).joinedload(Conversation.customer)
        )
        .where(Message.id == message_id)
    )
    if message is None:
        raise HTTPException(status_code=404, detail="Message was not found.")
    if message.role != "assistant":
        raise HTTPException(status_code=409, detail="Only assistant replies can be reviewed.")

    original_text = message.content
    existing = _latest_feedback(db, message.id)
    if existing is not None:
        expected_final_text = original_text if action == "approved" else final_text
        if (
            existing.action == action
            and existing.final_text == expected_final_text
            and existing.reason == reason
        ):
            return _review_response(message, existing, idempotent=True)
        raise HTTPException(status_code=409, detail="This reply has already been reviewed.")

    sent_feedback_only = (
        message.delivery_status == "sent"
        and action in {"approved", "edited", "rejected"}
    )
    if message.delivery_status != "pending" and not sent_feedback_only:
        raise HTTPException(status_code=409, detail="This reply is not awaiting review.")
    if sent_feedback_only and action == "edited" and not reason:
        raise HTTPException(
            status_code=422,
            detail="A reason is required when correcting a sent reply.",
        )

    approved_text = message.content if action == "approved" else final_text
    delivery_status = "sent" if sent_feedback_only else "rejected"
    email_payload: dict[str, str] | None = None
    email_idempotency_key: str | None = None
    if action != "rejected":
        if not approved_text:
            raise HTTPException(status_code=422, detail="The approved reply cannot be blank.")
        if not sent_feedback_only:
            if message.channel == "email":
                context = _email_review_context(message.delivery_context_json)
                try:
                    email_payload = build_reply_payload(
                        sender=context["sender"],
                        subject=context["subject"],
                        original_message_id=context["original_message_id"],
                        assistant_message_id=message.id,
                        reply={
                            "text": approved_text,
                            "citations": _citations_for_message(db, message),
                        },
                    )
                except EmailDeliveryError as error:
                    raise HTTPException(
                        status_code=503,
                        detail="The email reply could not be prepared for delivery.",
                    ) from error
                email_idempotency_key = (
                    "email-reply:"
                    + hashlib.sha256(
                        context["original_message_id"].encode("utf-8")
                    ).hexdigest()
                )
                email_payload["idempotency_key"] = email_idempotency_key
                delivery_status = "queued"
            elif message.channel in {"web", "webchat"}:
                delivery_status = "queued"
            else:
                raise HTTPException(
                    status_code=409,
                    detail="This reply uses an unsupported delivery channel.",
                )

    values: dict[str, Any] = {"delivery_status": delivery_status}
    if action == "edited" and not sent_feedback_only:
        values["content"] = final_text
    try:
        result = db.execute(
            update(Message)
            .where(
                Message.id == message.id,
                Message.delivery_status
                == ("sent" if sent_feedback_only else "pending"),
            )
            .values(**values)
        )
        if result.rowcount != 1:
            db.rollback()
            existing = _latest_feedback(db, message.id)
            if existing is not None and (
                existing.action == action
                and existing.final_text
                == (original_text if action == "approved" else final_text)
                and existing.reason == reason
            ):
                return _review_response(message, existing, idempotent=True)
            raise HTTPException(
                status_code=409,
                detail="This reply is no longer awaiting review.",
            )

        message.delivery_status = delivery_status
        if action == "edited" and not sent_feedback_only:
            message.content = final_text or ""
        if not sent_feedback_only:
            message.conversation.status = (
                "escalated" if action == "rejected" else "open"
            )
            message.conversation.last_message_at = utc_now()

        if email_payload is not None and email_idempotency_key is not None:
            enqueue_outbox(
                db,
                kind="email_reply",
                destination=email_payload["to"],
                payload=email_payload,
                idempotency_key=email_idempotency_key,
            )
        if message.channel == "email" and not sent_feedback_only:
            message.delivery_context_json = None

        source_message_id = _source_message_id(message)
        trace = (
            db.scalar(
                select(AgentTrace)
                .where(
                    AgentTrace.message_id == source_message_id,
                    AgentTrace.specialist != "router",
                )
                .order_by(AgentTrace.created_at.desc(), AgentTrace.id.desc())
            )
            if source_message_id
            else None
        )
        feedback = Feedback(
            id=str(uuid.uuid4()),
            message_id=message.id,
            reviewer_id=reviewer.id,
            agent_trace_id=trace.id if trace else None,
            action=action,
            original_text=original_text,
            final_text=approved_text,
            reason=reason,
            created_at=utc_now(),
        )
        db.add(feedback)
        db.commit()
        db.refresh(feedback)
        return _review_response(message, feedback, idempotent=False)
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        LOGGER.warning(
            "Could not persist reply review action (%s).",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="The review action could not be saved.",
        ) from error


def _latest_feedback(db: Session, message_id: str) -> Feedback | None:
    return db.scalar(
        select(Feedback)
        .where(Feedback.message_id == message_id)
        .order_by(Feedback.created_at.desc(), Feedback.id.desc())
    )


def _review_response(
    message: Message,
    feedback: Feedback,
    *,
    idempotent: bool,
) -> dict[str, Any]:
    return {
        "feedback_id": feedback.id,
        "action": feedback.action,
        "message_status": message.delivery_status,
        "delivery_status": message.delivery_status,
        "conversation_status": message.conversation.status,
        "idempotent": idempotent,
        "reviewer_id": feedback.reviewer_id,
        "reviewer_name": feedback.reviewer.display_name,
        "original_text": feedback.original_text,
        "final_text": feedback.final_text,
        "reason": feedback.reason,
    }


def _email_review_context(raw_context: str | None) -> dict[str, str]:
    if not raw_context:
        raise HTTPException(
            status_code=409,
            detail="Email delivery context is unavailable for this reply.",
        )
    try:
        context = json.loads(raw_context)
    except (json.JSONDecodeError, TypeError) as error:
        raise HTTPException(
            status_code=409,
            detail="Email delivery context is invalid for this reply.",
        ) from error
    if (
        not isinstance(context, dict)
        or not isinstance(context.get("sender"), str)
        or "@" not in context["sender"]
        or not isinstance(context.get("subject"), str)
        or not isinstance(context.get("original_message_id"), str)
        or not context["original_message_id"]
    ):
        raise HTTPException(
            status_code=409,
            detail="Email delivery context is incomplete for this reply.",
        )
    return context


def _source_message_id(message: Message) -> str | None:
    prefix, separator, source_id = (message.idempotency_key or "").partition(":")
    if prefix != "assistant" or not separator or not source_id:
        return None
    return source_id


def _citations_for_message(db: Session, message: Message) -> list[dict[str, Any]]:
    source_id = _source_message_id(message)
    if not source_id:
        return []
    traces = list(
        db.scalars(
            select(AgentTrace)
            .where(AgentTrace.message_id == source_id)
            .order_by(AgentTrace.created_at, AgentTrace.id)
        )
    )
    for trace in reversed(traces):
        if not trace.citations_json:
            continue
        try:
            citations = json.loads(trace.citations_json)
        except (json.JSONDecodeError, TypeError):
            LOGGER.warning("Stored trace citations could not be decoded.")
            return []
        return citations if isinstance(citations, list) else []
    return []
