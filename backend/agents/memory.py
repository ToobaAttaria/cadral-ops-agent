import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.models import (
    Conversation,
    Customer,
    Escalation,
    Message,
    Order,
    utc_now,
)


MAX_CONVERSATION_MESSAGES = 20
MAX_CUSTOMER_HISTORY_ITEMS = 10
SUPPORTED_CHANNELS = {"web", "webchat", "email"}


@dataclass(frozen=True)
class AgentMemory:
    conversation_id: str
    customer_id: str | None
    conversation_history: list[dict[str, Any]]
    customer_history: dict[str, list[dict[str, Any]]]
    past_corrections: list[dict[str, str]] = field(default_factory=list)
    approved_prompt_rules: list[str] = field(default_factory=list)

    def as_prompt_context(self) -> dict[str, Any]:
        return {
            "conversation_history": self.conversation_history,
            "customer_history": self.customer_history,
        }

    def as_specialist_prompt_context(self) -> dict[str, Any]:
        return {
            **self.as_prompt_context(),
            "past_corrections": self.past_corrections,
            "approved_prompt_rules": self.approved_prompt_rules,
        }


@dataclass(frozen=True)
class IncomingMessage:
    conversation: Conversation
    message: Message
    memory: AgentMemory
    created: bool
    prior_reply: Message | None = None


class ConversationAccessError(ValueError):
    pass


class SharedMemory:
    def __init__(self, db: Session) -> None:
        self.db = db

    def begin_message(
        self,
        *,
        channel: str,
        customer_email_or_id: str | None,
        text: str,
        conversation_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> IncomingMessage:
        if channel not in SUPPORTED_CHANNELS:
            raise ValueError("Unsupported conversation channel.")
        if not text.strip():
            raise ValueError("Message text must not be empty.")
        if idempotency_key is not None and len(idempotency_key) > 255:
            raise ValueError("Idempotency key must be at most 255 characters.")

        customer = self.resolve_customer(customer_email_or_id)
        if idempotency_key:
            existing = self.db.scalar(
                select(Message).where(Message.idempotency_key == idempotency_key)
            )
            if existing is not None:
                existing_conversation = self.db.get(
                    Conversation,
                    existing.conversation_id,
                )
                if (
                    existing.role != "customer"
                    or existing_conversation is None
                    or existing_conversation.channel != channel
                    or (conversation_id and existing.conversation_id != conversation_id)
                    or existing.content != text.strip()
                    or existing_conversation.customer_id
                    != (customer.id if customer else None)
                ):
                    raise ConversationAccessError(
                        "Idempotency key belongs to a different customer or message."
                    )
                return IncomingMessage(
                    conversation=existing_conversation,
                    message=existing,
                    memory=self.load(
                        existing_conversation.id,
                        existing_conversation.customer_id,
                    ),
                    created=False,
                    prior_reply=self._find_reply(existing),
                )

        conversation = self._get_or_create_conversation(
            channel=channel,
            customer=customer,
            conversation_id=conversation_id,
        )

        message = Message(
            id=str(uuid.uuid4()),
            conversation_id=conversation.id,
            role="customer",
            content=text.strip(),
            channel=channel,
            idempotency_key=idempotency_key,
            delivery_status="sent",
            created_at=utc_now(),
        )
        conversation.last_message_at = message.created_at
        self.db.add(message)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            if idempotency_key is None:
                raise
            existing = self.db.scalar(
                select(Message).where(Message.idempotency_key == idempotency_key)
            )
            if existing is None:
                raise
            conversation = self.db.get(Conversation, existing.conversation_id)
            if (
                conversation is None
                or existing.role != "customer"
                or conversation.channel != channel
                or (conversation_id and conversation.id != conversation_id)
                or existing.content != text.strip()
                or conversation.customer_id != (customer.id if customer else None)
            ):
                raise ConversationAccessError(
                    "Idempotency key belongs to a different customer or message."
                )
            return IncomingMessage(
                conversation=conversation,
                message=existing,
                memory=self.load(conversation.id, conversation.customer_id),
                created=False,
                prior_reply=self._find_reply(existing),
            )

        self.db.refresh(message)
        self.db.refresh(conversation)
        return IncomingMessage(
            conversation=conversation,
            message=message,
            memory=self.load(conversation.id, conversation.customer_id),
            created=True,
        )

    def resolve_customer(self, customer_email_or_id: str | None) -> Customer | None:
        identifier = (customer_email_or_id or "").strip()
        if not identifier:
            return None
        return self.db.scalar(
            select(Customer).where(
                or_(
                    Customer.id == identifier,
                    Customer.external_reference == identifier,
                    func.lower(Customer.email) == identifier.casefold(),
                )
            )
        )

    def load(self, conversation_id: str, customer_id: str | None) -> AgentMemory:
        messages = list(
            self.db.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.desc(), Message.id.desc())
                .limit(MAX_CONVERSATION_MESSAGES)
            )
        )
        conversation_history = [
            {
                "role": message.role,
                "content": message.content,
                "created_at": _timestamp(message.created_at),
            }
            for message in reversed(messages)
        ]
        customer_history = {
            "past_conversations": [],
            "orders": [],
            "escalations": [],
        }
        if customer_id is not None:
            customer_history["past_conversations"] = self._past_conversations(
                conversation_id,
                customer_id,
            )
            customer_history["orders"] = self._orders(customer_id)
            customer_history["escalations"] = self._escalations(customer_id)
        return AgentMemory(
            conversation_id=conversation_id,
            customer_id=customer_id,
            conversation_history=conversation_history,
            customer_history=customer_history,
        )

    def save_assistant_message(
        self,
        *,
        conversation: Conversation,
        source_message: Message,
        text: str,
        status: str,
    ) -> Message:
        idempotency_key = f"assistant:{source_message.id}"
        existing = self.db.scalar(
            select(Message).where(Message.idempotency_key == idempotency_key)
        )
        if existing is not None:
            return existing
        message = Message(
            id=str(uuid.uuid4()),
            conversation_id=conversation.id,
            role="assistant",
            content=text,
            channel=conversation.channel,
            idempotency_key=idempotency_key,
            delivery_status=(
                "pending"
                if conversation.channel == "email"
                or status in {"pending_review", "needs_human"}
                else "queued"
            ),
            created_at=utc_now(),
        )
        conversation.status = "escalated" if status == "needs_human" else "open"
        conversation.last_message_at = message.created_at
        self.db.add(message)
        self.db.commit()
        self.db.refresh(message)
        return message

    def _get_or_create_conversation(
        self,
        *,
        channel: str,
        customer: Customer | None,
        conversation_id: str | None,
    ) -> Conversation:
        if conversation_id:
            conversation = self.db.get(Conversation, conversation_id)
            if conversation is None:
                raise LookupError("Conversation was not found.")
            if conversation.channel != channel:
                raise ConversationAccessError(
                    "Channel does not match the existing conversation."
                )
            if conversation.customer_id is not None and (
                customer is None or conversation.customer_id != customer.id
            ):
                raise ConversationAccessError(
                    "Customer identity does not match the conversation."
                )
            if conversation.customer_id is None and customer is not None:
                conversation.customer_id = customer.id
            return conversation

        conversation = Conversation(
            id=str(uuid.uuid4()),
            customer_id=customer.id if customer else None,
            channel=channel,
            status="open",
        )
        self.db.add(conversation)
        self.db.flush()
        return conversation

    def _find_reply(self, message: Message) -> Message | None:
        return self.db.scalar(
            select(Message)
            .where(
                Message.conversation_id == message.conversation_id,
                Message.role == "assistant",
                Message.idempotency_key == f"assistant:{message.id}",
            )
        )

    def _past_conversations(
        self,
        conversation_id: str,
        customer_id: str,
    ) -> list[dict[str, Any]]:
        conversations = list(
            self.db.scalars(
                select(Conversation)
                .where(
                    Conversation.customer_id == customer_id,
                    Conversation.id != conversation_id,
                )
                .order_by(Conversation.updated_at.desc())
                .limit(MAX_CUSTOMER_HISTORY_ITEMS)
            )
        )
        result = []
        for item in conversations:
            recent_messages = self.db.scalars(
                select(Message)
                .where(Message.conversation_id == item.id)
                .order_by(Message.created_at.desc(), Message.id.desc())
                .limit(4)
            )
            result.append(
                {
                    "channel": item.channel,
                    "status": item.status,
                    "summary": item.summary,
                    "created_at": _timestamp(item.created_at),
                    "recent_messages": [
                        {
                            "role": message.role,
                            "content": message.content[:500],
                        }
                        for message in reversed(list(recent_messages))
                    ],
                }
            )
        return result

    def _orders(self, customer_id: str) -> list[dict[str, Any]]:
        orders = self.db.scalars(
            select(Order)
            .where(Order.customer_id == customer_id)
            .order_by(Order.created_at.desc())
            .limit(MAX_CUSTOMER_HISTORY_ITEMS)
        )
        return [
            {
                "order_number": order.order_number,
                "status": order.status,
                "payment_status": order.payment_status,
                "total_minor": order.subtotal_minor + order.shipping_minor,
                "refund_minor": order.refund_minor,
                "currency": order.currency,
            }
            for order in orders
        ]

    def _escalations(self, customer_id: str) -> list[dict[str, Any]]:
        escalations = self.db.scalars(
            select(Escalation)
            .where(Escalation.customer_id == customer_id)
            .order_by(Escalation.created_at.desc())
            .limit(MAX_CUSTOMER_HISTORY_ITEMS)
        )
        return [
            {
                "reason": item.reason,
                "priority": item.priority,
                "status": item.status,
                "summary": item.summary,
                "created_at": _timestamp(item.created_at),
            }
            for item in escalations
        ]


def _timestamp(value: datetime | None) -> str:
    return value.isoformat() if value is not None else ""
