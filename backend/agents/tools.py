import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.config import settings
from backend.db.models import Order, OrderItem, Refund


ORDER_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_order_status",
            "description": "Look up a specific order belonging to the identified customer.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_number": {
                        "type": "string",
                        "pattern": "^CAD-UK-[0-9]{6}$",
                    }
                },
                "required": ["order_number"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "issue_refund",
            "description": "Record an eligible refund in GBP for a delivered order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_number": {
                        "type": "string",
                        "pattern": "^CAD-UK-[0-9]{6}$",
                    },
                    "amount": {
                        "type": "number",
                        "exclusiveMinimum": 0,
                        "description": (
                            "Optional. If omitted, use the order's remaining refundable "
                            "balance after ownership and policy checks."
                        ),
                    },
                    "reason": {"type": "string", "minLength": 1, "maxLength": 500},
                },
                "required": ["order_number", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_order",
            "description": "Update an allowlisted field on a specific order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_number": {
                        "type": "string",
                        "pattern": "^CAD-UK-[0-9]{6}$",
                    },
                    "field": {
                        "type": "string",
                        "enum": [
                            "status",
                            "carrier",
                            "tracking_number",
                            "estimated_delivery_at",
                        ],
                    },
                    "value": {"type": "string"},
                },
                "required": ["order_number", "field", "value"],
            },
        },
    },
]

ALLOWED_ORDER_STATUSES = {
    "pending",
    "paid",
    "processing",
    "shipped",
    "delivered",
    "cancelled",
    "returned",
    "refunded",
}
ALLOWED_UPDATE_FIELDS = {
    "status",
    "carrier",
    "tracking_number",
    "estimated_delivery_at",
}


class OrderToolError(ValueError):
    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


class OrderTools:
    def __init__(self, db: Session, customer_id: str | None) -> None:
        self.db = db
        self.customer_id = customer_id

    def get_order_status(self, order_number: str) -> dict[str, Any]:
        order = self._owned_order(order_number)
        total_minor = order.subtotal_minor + order.shipping_minor
        return {
            "order_number": order.order_number,
            "status": order.status,
            "payment_status": order.payment_status,
            "total_minor": total_minor,
            "refund_minor": order.refund_minor,
            "remaining_minor": max(0, total_minor - order.refund_minor),
            "currency": order.currency,
            "carrier": order.carrier,
            "tracking_number": order.tracking_number,
            "estimated_delivery_at": _date_value(order.estimated_delivery_at),
            "items": [
                {
                    "sku": item.product.sku,
                    "name": item.product.name,
                    "quantity": item.quantity,
                }
                for item in order.order_items
            ],
        }

    def issue_refund(
        self,
        *,
        order_number: str,
        amount: Any,
        reason: str,
        idempotency_key: str,
        tool_call_id: str,
    ) -> dict[str, Any]:
        order = self._owned_order(order_number)
        amount_minor = _amount_minor(amount)
        reason = reason.strip()
        if not reason or len(reason) > 500:
            raise OrderToolError("invalid_reason", "Refund reason must be 1 to 500 characters.")
        if not idempotency_key or len(idempotency_key) > 255:
            raise OrderToolError("invalid_idempotency_key", "Refund idempotency key is invalid.")

        existing_refund = self.db.scalar(
            select(Refund).where(Refund.idempotency_key == idempotency_key)
        )
        if existing_refund is not None:
            if (
                existing_refund.order_id == order.id
                and existing_refund.amount_minor == amount_minor
                and existing_refund.reason == reason.strip()
            ):
                return {
                    "refund_id": existing_refund.id,
                    "order_number": order.order_number,
                    "amount_minor": existing_refund.amount_minor,
                    "currency": existing_refund.currency,
                    "refund_minor": order.refund_minor,
                    "payment_status": order.payment_status,
                    "replayed": True,
                }
            raise OrderToolError(
                "idempotency_conflict",
                "This idempotency key was already used for a different refund.",
            )

        if order.status != "delivered":
            raise OrderToolError(
                "order_not_delivered",
                "A refund can only be recorded for a delivered order.",
            )
        if order.currency != "GBP":
            raise OrderToolError("unsupported_currency", "Refunds are currently limited to GBP.")
        refund_limit_minor = int(
            (settings.refund_limit_gbp * 100).to_integral_value(rounding=ROUND_DOWN)
        )
        if refund_limit_minor <= 0 or amount_minor > refund_limit_minor:
            raise OrderToolError(
                "refund_limit_exceeded",
                f"Refund amount exceeds the configured per-refund limit of "
                f"£{settings.refund_limit_gbp:.2f}.",
            )
        total_minor = order.subtotal_minor + order.shipping_minor
        remaining_minor = total_minor - order.refund_minor
        if amount_minor > remaining_minor:
            raise OrderToolError(
                "refund_exceeds_remaining_total",
                "Refund amount exceeds the order total minus previous refunds.",
            )

        order.refund_minor += amount_minor
        order.payment_status = (
            "refunded" if order.refund_minor == total_minor else "partially_refunded"
        )
        order.updated_at = datetime.now(timezone.utc)
        refund = Refund(
            id=str(uuid.uuid4()),
            order_id=order.id,
            tool_call_id=tool_call_id,
            amount_minor=amount_minor,
            currency=order.currency,
            reason=reason,
            idempotency_key=idempotency_key,
        )
        self.db.add(refund)
        self.db.flush()
        return {
            "refund_id": refund.id,
            "order_number": order.order_number,
            "amount_minor": amount_minor,
            "currency": order.currency,
            "refund_minor": order.refund_minor,
            "payment_status": order.payment_status,
            "replayed": False,
        }

    def update_order(
        self,
        *,
        order_number: str,
        field: str,
        value: str,
    ) -> dict[str, Any]:
        if field not in ALLOWED_UPDATE_FIELDS:
            raise OrderToolError("field_not_allowed", "This order field cannot be updated.")
        order = self._owned_order(order_number)
        previous_value = getattr(order, field)
        normalized_value: Any = value.strip()
        if field == "status":
            normalized_value = normalized_value.casefold()
            if normalized_value not in ALLOWED_ORDER_STATUSES:
                raise OrderToolError("invalid_status", "Order status is not allowed.")
            if (
                normalized_value == "refunded"
                and order.refund_minor < order.subtotal_minor + order.shipping_minor
            ):
                raise OrderToolError(
                    "refund_not_complete",
                    "Use the refund tool to record a refund before changing this status.",
                )
        elif field in {"carrier", "tracking_number"}:
            maximum_length = 50 if field == "carrier" else 100
            if not normalized_value or len(normalized_value) > maximum_length:
                raise OrderToolError("invalid_value", f"{field} must be 1 to {maximum_length} characters.")
        elif field == "estimated_delivery_at":
            normalized_value = _parse_datetime(normalized_value)

        setattr(order, field, normalized_value)
        order.updated_at = datetime.now(timezone.utc)
        self.db.flush()
        return {
            "order_number": order.order_number,
            "field": field,
            "previous_value": _date_value(previous_value),
            "value": _date_value(normalized_value),
        }

    def _owned_order(self, order_number: str) -> Order:
        if self.customer_id is None:
            raise OrderToolError(
                "customer_not_identified",
                "Please provide the order number and the email address used at checkout.",
            )
        if not order_number.strip():
            raise OrderToolError("invalid_order_number", "Order number is required.")
        order = self.db.scalar(
            select(Order)
            .options(
                selectinload(Order.order_items).selectinload(OrderItem.product),
            )
            .where(Order.order_number == order_number.strip())
        )
        if order is None or order.customer_id != self.customer_id:
            raise OrderToolError(
                "order_not_found",
                "The order could not be found for the identified customer.",
            )
        return order


def _amount_minor(value: Any) -> int:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise OrderToolError("invalid_amount", "Refund amount must be a valid GBP amount.") from error
    if not amount.is_finite() or amount <= 0:
        raise OrderToolError("invalid_amount", "Refund amount must be greater than zero.")
    minor_units = amount * 100
    if minor_units != minor_units.to_integral_value():
        raise OrderToolError("invalid_amount", "Refund amount cannot contain fractions of a penny.")
    return int(minor_units)


def _parse_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise OrderToolError(
            "invalid_datetime",
            "estimated_delivery_at must be an ISO 8601 timestamp.",
        ) from error
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def _date_value(value: datetime | str | None) -> str | None:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, datetime) else value
