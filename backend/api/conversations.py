import json
import logging
import time
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, literal, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload
from starlette.responses import StreamingResponse

from backend.auth import require_roles
from backend.db.database import SessionLocal, get_db
from backend.db.models import AgentTrace, Conversation, Customer, Message, ToolCall


router = APIRouter(
    prefix="/api/v1/conversations",
    tags=["conversations"],
    dependencies=[Depends(require_roles("admin", "agent"))],
)
_CONVERSATION_STATUSES = {
    "open",
    "pending_review",
    "escalated",
    "resolved",
    "closed",
    "failed",
}
LOGGER = logging.getLogger(__name__)


@router.get("")
def list_conversations(
    status: str | None = Query(default=None, max_length=100),
    channel: Literal["web", "email"] | None = None,
    assigned_to: str | None = Query(default=None, max_length=36),
    search: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    statuses = _parse_status_filter(status)
    latest_message = _latest_message_subquery()
    filters = []

    if statuses:
        filters.append(Conversation.status.in_(statuses))
    if channel:
        filters.append(
            Conversation.channel.in_(("web", "webchat"))
            if channel == "web"
            else Conversation.channel == channel
        )
    if assigned_to:
        filters.append(Conversation.assigned_user_id == assigned_to)
    if search:
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                Conversation.id.ilike(pattern),
                Customer.display_name.ilike(pattern),
                Customer.external_reference.ilike(pattern),
                latest_message.c.content.ilike(pattern),
            )
        )

    joins = (
        Conversation.customer_id == Customer.id,
        (latest_message.c.conversation_id == Conversation.id)
        & (latest_message.c.row_number == 1),
    )
    total = db.scalar(
        select(func.count(Conversation.id))
        .select_from(Conversation)
        .outerjoin(Customer, joins[0])
        .outerjoin(latest_message, joins[1])
        .where(*filters)
    ) or 0
    rows = db.execute(
        select(
            Conversation,
            Customer,
            latest_message.c.content,
            latest_message.c.created_at,
        )
        .outerjoin(Customer, joins[0])
        .outerjoin(latest_message, joins[1])
        .where(*filters)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    ).all()

    return {
        "items": [
            _conversation_list_item(
                conversation,
                customer,
                last_message,
                last_message_at,
            )
            for conversation, customer, last_message, last_message_at in rows
        ],
        "page": page,
        "limit": limit,
        "total": total,
    }


@router.get("/stream")
def stream_conversation(
    conversation_id: str = Query(min_length=1, max_length=36),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    if db.get(Conversation, conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation was not found.")
    return StreamingResponse(
        _stream_conversation(conversation_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{conversation_id}")
def get_conversation(
    conversation_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conversation = db.scalar(
        select(Conversation)
        .options(
            joinedload(Conversation.customer),
            selectinload(Conversation.messages).selectinload(Message.feedback),
        )
        .where(Conversation.id == conversation_id)
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation was not found.")

    customer = conversation.customer
    return {
        "id": conversation.id,
        "customer": (
            {
                "id": customer.id,
                "external_reference": customer.external_reference,
                "display_name": customer.display_name,
                "risk_tier": customer.risk_tier,
            }
            if customer
            else None
        ),
        "channel": _public_channel(conversation.channel),
        "status": conversation.status,
        "summary": conversation.summary,
        "assigned_user_id": conversation.assigned_user_id,
        "created_at": _timestamp(conversation.created_at),
        "updated_at": _timestamp(conversation.updated_at),
        "messages": [
            {
                "id": message.id,
                "sender": message.role,
                "role": message.role,
                "content": message.content,
                "channel": _public_channel(message.channel),
                "status": message.delivery_status,
                "delivery_status": message.delivery_status,
                "review_action": _message_review_action(message),
                "created_at": _timestamp(message.created_at),
            }
            for message in sorted(
                conversation.messages,
                key=lambda item: (_timestamp(item.created_at) or "", item.id),
            )
        ],
    }


def _message_review_action(message: Message) -> str | None:
    feedback = max(
        message.feedback,
        key=lambda item: (item.created_at, item.id),
        default=None,
    )
    return feedback.action if feedback else None


@router.get("/{conversation_id}/traces")
def get_conversation_traces(
    conversation_id: str,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if db.get(Conversation, conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation was not found.")

    replies = (
        select(
            AgentTrace.message_id.label("source_message_id"),
            Message.id.label("reply_id"),
            Message.created_at.label("reply_created_at"),
        )
        .join(
            Message,
            Message.idempotency_key
            == literal("assistant:") + AgentTrace.message_id,
        )
        .where(AgentTrace.conversation_id == conversation_id)
        .group_by(AgentTrace.message_id, Message.id, Message.created_at)
        .subquery()
    )
    total = db.scalar(select(func.count()).select_from(replies)) or 0
    reply_rows = db.execute(
        select(
            replies.c.source_message_id,
            replies.c.reply_id,
            replies.c.reply_created_at,
        )
        .order_by(replies.c.reply_created_at.desc(), replies.c.reply_id.desc())
        .offset((page - 1) * limit)
        .limit(limit)
    ).all()
    if not reply_rows:
        return {"items": [], "page": page, "limit": limit, "total": total}

    source_ids = [row.source_message_id for row in reply_rows]
    reply_ids = [row.reply_id for row in reply_rows]
    trace_rows = list(
        db.scalars(
            select(AgentTrace)
            .options(selectinload(AgentTrace.tool_calls))
            .where(
                AgentTrace.conversation_id == conversation_id,
                AgentTrace.message_id.in_(source_ids),
            )
            .order_by(AgentTrace.created_at, AgentTrace.id)
        )
    )
    replies_by_id = {
        message.id: message
        for message in db.scalars(
            select(Message).where(Message.id.in_(reply_ids))
        )
    }
    traces_by_source: dict[str, list[AgentTrace]] = {}
    for trace in trace_rows:
        traces_by_source.setdefault(trace.message_id, []).append(trace)

    return {
        "items": [
            _reply_trace(
                replies_by_id[row.reply_id],
                traces_by_source.get(row.source_message_id, []),
            )
            for row in reply_rows
            if row.reply_id in replies_by_id
        ],
        "page": page,
        "limit": limit,
        "total": total,
    }


def _stream_conversation(conversation_id: str) -> Iterator[str]:
    previous_snapshot: str | None = None
    last_event_at = time.monotonic()
    while True:
        db = SessionLocal()
        try:
            snapshot = get_conversation(conversation_id, db)
        except HTTPException as error:
            if error.status_code != 404:
                raise
            yield _sse_event("error", {"detail": error.detail})
            return
        finally:
            db.close()

        serialized = json.dumps(
            snapshot,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        if serialized != previous_snapshot:
            yield f"event: conversation\ndata: {serialized}\n\n"
            previous_snapshot = serialized
            last_event_at = time.monotonic()
        elif time.monotonic() - last_event_at >= 15:
            yield ": keep-alive\n\n"
            last_event_at = time.monotonic()
        time.sleep(1)


def _parse_status_filter(status: str | None) -> list[str]:
    if not status:
        return []
    statuses = list(dict.fromkeys(item.strip() for item in status.split(",") if item.strip()))
    invalid = sorted(set(statuses) - _CONVERSATION_STATUSES)
    if invalid:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported conversation status: {', '.join(invalid)}.",
        )
    return statuses


def _latest_message_subquery():
    return (
        select(
            Message.conversation_id.label("conversation_id"),
            Message.content.label("content"),
            Message.created_at.label("created_at"),
            func.row_number()
            .over(
                partition_by=Message.conversation_id,
                order_by=(Message.created_at.desc(), Message.id.desc()),
            )
            .label("row_number"),
        )
        .subquery()
    )


def _conversation_list_item(
    conversation: Conversation,
    customer: Customer | None,
    last_message: str | None,
    last_message_at: datetime | None,
) -> dict[str, Any]:
    return {
        "id": conversation.id,
        "customer": (
            {
                "id": customer.id,
                "display_name": customer.display_name,
            }
            if customer
            else None
        ),
        "channel": _public_channel(conversation.channel),
        "status": conversation.status,
        "assigned_user_id": conversation.assigned_user_id,
        "last_message_preview": (last_message or "")[:200],
        "last_message_at": _timestamp(last_message_at),
        "created_at": _timestamp(conversation.created_at),
        "updated_at": _timestamp(conversation.updated_at),
    }


def _public_channel(channel: str) -> str:
    return "web" if channel == "webchat" else channel


def _timestamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _sse_event(event: str, data: dict[str, Any]) -> str:
    return (
        f"event: {event}\n"
        f"data: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}\n\n"
    )


def _reply_trace(reply: Message, traces: list[AgentTrace]) -> dict[str, Any]:
    ordered = sorted(traces, key=lambda trace: (trace.created_at, trace.id))
    router = next((trace for trace in ordered if trace.specialist == "router"), None)
    specialist_traces = [
        trace for trace in ordered if trace.specialist != "router"
    ]
    specialist = specialist_traces[-1] if specialist_traces else None
    citation_trace = next(
        (trace for trace in reversed(specialist_traces) if trace.citations_json),
        None,
    )
    tool_calls = [
        _tool_call_summary(call)
        for trace in ordered
        for call in sorted(trace.tool_calls, key=lambda item: (item.started_at, item.id))
    ]
    input_tokens = sum(trace.input_tokens or 0 for trace in ordered)
    output_tokens = sum(trace.output_tokens or 0 for trace in ordered)
    return {
        "reply": {
            "id": reply.id,
            "status": reply.delivery_status,
            "created_at": _timestamp(reply.created_at),
        },
        "router": (
            {
                "agent": router.router_agent,
                "route": router.route,
                "confidence": router.route_confidence,
                "status": router.status,
                "reason": router.reason_summary,
            }
            if router
            else None
        ),
        "specialist": _trace_step(specialist) if specialist else None,
        "steps": [_trace_step(trace) for trace in ordered],
        "tool_calls": tool_calls,
        "citations": (
            _safe_citations(citation_trace.citations_json)
            if citation_trace
            else []
        ),
        "latency_ms": sum(trace.latency_ms or 0 for trace in ordered),
        "tokens": {
            "input": input_tokens,
            "output": output_tokens,
            "total": input_tokens + output_tokens,
        },
        "estimated_cost_minor": sum(
            trace.estimated_cost_minor or 0 for trace in ordered
        ),
        "estimated_cost_available": all(
            trace.estimated_cost_available for trace in ordered
        ),
    }


def _trace_step(trace: AgentTrace) -> dict[str, Any]:
    return {
        "agent": trace.specialist,
        "route": trace.route,
        "status": trace.status,
        "reason": trace.reason_summary,
        "provider": trace.provider,
        "model": trace.model_name,
        "latency_ms": trace.latency_ms,
        "input_tokens": trace.input_tokens,
        "output_tokens": trace.output_tokens,
        "estimated_cost_minor": trace.estimated_cost_minor,
        "estimated_cost_available": trace.estimated_cost_available,
        "created_at": _timestamp(trace.created_at),
    }


def _tool_call_summary(tool_call: ToolCall) -> dict[str, Any]:
    try:
        arguments = json.loads(tool_call.arguments_json)
    except (json.JSONDecodeError, TypeError):
        LOGGER.warning("Stored tool arguments could not be decoded.")
        arguments = {}
    argument_labels = {
        "order_number": "Order identifier provided",
        "amount_minor": "Refund amount provided",
        "currency": "Currency provided",
        "field": "Update field provided",
        "value": "Update value provided",
        "reason": "Reason provided",
        "query": "Search query provided",
        "top_k": "Result limit provided",
        "chunk_ids": "Source identifiers provided",
    }
    labels = [
        label for key, label in argument_labels.items()
        if isinstance(arguments, dict) and key in arguments
    ]
    result_summary = _safe_result_summary(tool_call)
    return {
        "name": tool_call.tool_name,
        "arguments_summary": "; ".join(labels) if labels else "No safe arguments recorded.",
        "result_summary": result_summary,
        "status": tool_call.status,
    }


def _safe_result_summary(tool_call: ToolCall) -> str:
    if tool_call.status == "pending":
        return "Tool is awaiting approval."
    if tool_call.status != "success":
        return f"Tool ended with status: {tool_call.status}."
    try:
        result = json.loads(tool_call.result_json or "{}")
    except (json.JSONDecodeError, TypeError):
        LOGGER.warning("Stored tool result could not be decoded.")
        result = {}
    if not isinstance(result, dict):
        result = {}
    if tool_call.tool_name == "get_order_status":
        status = result.get("status")
        if status in {"processing", "shipped", "delivered", "cancelled", "returned"}:
            return f"Order lookup returned status: {status}."
        return "Order status lookup completed."
    if tool_call.tool_name == "issue_refund":
        return "Refund action completed."
    if tool_call.tool_name == "update_order":
        field = result.get("field")
        if field in {"status", "carrier", "tracking_number", "estimated_delivery_at"}:
            return f"Order update completed for field: {field}."
        return "Order update completed."
    return "Tool completed successfully."


def _safe_citations(citations_json: str) -> list[dict[str, Any]]:
    try:
        citations = json.loads(citations_json)
    except (json.JSONDecodeError, TypeError):
        LOGGER.warning("Stored trace citations could not be decoded.")
        return []
    if not isinstance(citations, list):
        return []
    allowed = {"id", "title", "source", "location", "page", "chunk_id"}
    return [
        {key: value for key, value in citation.items() if key in allowed}
        for citation in citations
        if isinstance(citation, dict)
    ]
