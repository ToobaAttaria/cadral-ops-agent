from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from backend.auth import require_roles
from backend.db.database import get_db
from backend.db.models import Conversation, Customer, Message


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


@router.get("/{conversation_id}")
def get_conversation(
    conversation_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conversation = db.scalar(
        select(Conversation)
        .options(
            joinedload(Conversation.customer),
            selectinload(Conversation.messages),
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
                "created_at": _timestamp(message.created_at),
            }
            for message in sorted(
                conversation.messages,
                key=lambda item: (_timestamp(item.created_at) or "", item.id),
            )
        ],
    }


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
