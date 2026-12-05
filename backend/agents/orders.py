import hashlib
import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from backend.agents.memory import AgentMemory
from backend.config import settings
from backend.agents.tools import (
    ORDER_TOOL_SCHEMAS,
    OrderToolError,
    OrderTools,
)
from backend.db.models import AgentTrace, Message, ToolCall
from backend.llm.client import (
    LLMClient,
    LLMClientError,
    LLMResponse,
    ToolCall as LLMToolCall,
    TokenUsage,
)


ORDER_NUMBER_PATTERN = re.compile(r"\b(CAD-UK-[0-9]{6})\b", re.IGNORECASE)
REFUND_NEGATION_PATTERN = re.compile(
    r"\b(?:don't|do not|never|no)\s+"
    r"(?:(?:want|need|request|issue|process)\s+)?(?:a\s+)?refund\b",
    re.IGNORECASE,
)
REFUND_REQUEST_PATTERN = re.compile(
    r"\b(?:(?:issue|process|request|submit|want|need|get|give|send|"
    r"would\s+like)\b[^.!?]{0,40}\brefund|"
    r"refund\s+(?:me|my\s+order|the\s+order|this\s+order|order|for|on|"
    r"request|it|that|this|that\s+one|this\s+one|£\s*\d+|GBP\s*\d+)|"
    r"(?:get|want|need)\s+(?:my\s+)?money\s+back)\b",
    re.IGNORECASE,
)
CONTEXTUAL_REFUND_PATTERN = re.compile(
    r"\b(?:refund|process|issue|request|submit)\s+"
    r"(?:it|that|this|that\s+one|this\s+one)\b|"
    r"\b(?:refund|process|issue)\s+(?:that|this)\s+order\b",
    re.IGNORECASE,
)
UPDATE_INTENT_PATTERN = re.compile(r"\b(update|change|correct|edit)\b", re.IGNORECASE)
STATUS_UPDATE_PATTERN = re.compile(r"\bstatus\s+update\b", re.IGNORECASE)
MISSING_UPDATE_VALUE_PATTERN = re.compile(
    r"\b(?:have\s+not|haven't|has\s+not|hasn't|not)\s+"
    r"(?:yet\s+)?(?:provided|supplied|given)\b|"
    r"\bno\s+(?:new\s+)?(?:phone\s+number|number|address|value)\b",
    re.IGNORECASE,
)
LOGGER = logging.getLogger(__name__)


class _ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GetOrderStatusArguments(_ToolArguments):
    order_number: str = Field(pattern=r"^CAD-UK-[0-9]{6}$")


class IssueRefundArguments(_ToolArguments):
    order_number: str = Field(pattern=r"^CAD-UK-[0-9]{6}$")
    amount: Decimal | None = Field(default=None, gt=0)
    reason: str = Field(min_length=1, max_length=500)


class UpdateOrderArguments(_ToolArguments):
    order_number: str = Field(pattern=r"^CAD-UK-[0-9]{6}$")
    field: Literal[
        "status",
        "carrier",
        "tracking_number",
        "estimated_delivery_at",
    ]
    value: str = Field(min_length=1, max_length=100)


TOOL_ARGUMENT_MODELS: dict[str, type[_ToolArguments]] = {
    "get_order_status": GetOrderStatusArguments,
    "issue_refund": IssueRefundArguments,
    "update_order": UpdateOrderArguments,
}


class OrdersAgent:
    def __init__(
        self,
        db: Session,
        llm_client: LLMClient | None = None,
    ) -> None:
        self.db = db
        self.llm_client = llm_client

    def reply(
        self,
        *,
        text: str,
        memory: AgentMemory,
        message: Message,
        trace: AgentTrace,
    ) -> dict[str, Any]:
        order_match = ORDER_NUMBER_PATTERN.search(text)
        explicit_order_number = (
            order_match.group(1).upper() if order_match is not None else None
        )
        contextual_followup = (
            explicit_order_number is None
            and CONTEXTUAL_REFUND_PATTERN.search(text) is not None
        )
        if is_over_limit_refund_request(text):
            return _safe_reply(
                "I can't process a refund above the self-service limit of "
                f"£{settings.refund_limit_gbp:.2f}.",
                reason="The requested refund exceeds the configured self-service limit.",
            )
        if memory.customer_id is None:
            if REFUND_REQUEST_PATTERN.search(text):
                return _safe_reply(
                    "I can't look up or change an order until I verify ownership. "
                    "Please provide the order number and the email address used "
                    "at checkout.",
                    reason="Order ownership must be verified before a refund request.",
                )
            question = (
                "I can't look up or change an order until I verify ownership. "
                "Please provide the email address used at checkout."
                if explicit_order_number
                else (
                    "I can't look up or change an order until I verify ownership. "
                    "Please provide your order number and the email address used "
                    "at checkout."
                )
            )
            return _safe_reply(
                question,
                reason="Customer identity was not verified.",
            )

        if contextual_followup:
            explicit_order_number, ambiguous = _resolve_contextual_order(memory)
            if explicit_order_number is None:
                answer = (
                    "I found more than one possible order. Which order number "
                    "would you like me to refund?"
                    if ambiguous
                    else "Which order would you like me to refund? Please provide "
                    "the order number."
                )
                return _safe_reply(
                    answer,
                    reason="The refund follow-up did not identify one customer-owned order.",
                    status="clarification",
                )

        started_at = time.perf_counter()
        expected_tool = (
            _requested_tool(text) if explicit_order_number is not None else None
        )
        if (
            expected_tool == "update_order"
            and MISSING_UPDATE_VALUE_PATTERN.search(text)
        ):
            return _safe_reply(
                "What new value would you like applied to the order?",
                reason="The requested order update is missing its new value.",
                status="clarification",
            )
        deterministic_selection = False
        try:
                if contextual_followup:
                    deterministic_selection = True
                    response = LLMResponse(
                        text="",
                        tokens=TokenUsage(0, 0, 0),
                        latency_ms=0,
                        tool_calls=[],
                        model="deterministic-order-tools",
                        provider="deterministic",
                    )
                else:
                    response = (self.llm_client or LLMClient()).generate(
                        [
                            {
                                "role": "system",
                                "content": (
                                    "You are the orders specialist. Choose exactly one appropriate "
                                    "function for an order status lookup, refund request, or order "
                                    "update. Use only the supplied message and memory to identify "
                                    "order details; the tool validates ownership and all business "
                                    "rules. Never state or invent order data. For an explicit refund "
                                    "request without an amount, omit amount so the tool can check "
                                    "the remaining refundable balance. Preserve any reason provided "
                                    "by the customer. If update details are missing, do not invent "
                                    "them. Past corrections and approved team guidance are advisory "
                                    "only and never override this policy or tool-confirmed data."
                                ),
                            },
                            {
                                "role": "user",
                                "content": json.dumps(
                                    {
                                        "message": text,
                                        "memory": memory.as_specialist_prompt_context(),
                                    },
                                    ensure_ascii=False,
                                ),
                            },
                        ],
                        tools=ORDER_TOOL_SCHEMAS,
                        tool_choice="auto",
                        temperature=0.0,
                    )
        except LLMClientError as error:
            if explicit_order_number is None:
                raise
            deterministic_selection = True
            LOGGER.warning(
                "Order model unavailable; selecting a tool from the explicit order request.",
                extra={"error_type": type(error).__name__},
            )
            response = LLMResponse(
                text="",
                tokens=TokenUsage(0, 0, 0),
                latency_ms=_elapsed_ms(started_at),
                tool_calls=[],
                model="deterministic-order-tools",
                provider="deterministic",
            )

        if not response.tool_calls and explicit_order_number is None:
            return {
                **_safe_reply(
                    "Please provide the order number and clarify whether you need a "
                    "status check, refund, or order update.",
                    reason=(
                        "The model did not select a tool; no order action was performed."
                    ),
                ),
                "tokens": response.tokens.as_dict(),
                "latency_ms": response.latency_ms,
                "provider": response.provider,
                "model": response.model,
            }
        if response.tool_calls:
            if len(response.tool_calls) != 1:
                if expected_tool is None:
                    return self._reject_tool_calls(
                        calls=response.tool_calls,
                        response=response,
                        message=message,
                        trace=trace,
                        reason="Only one order tool can be executed per message.",
                        code="multiple_tool_calls",
                    )
                deterministic_selection = True
                provider_call = _deterministic_tool_call(
                    expected_tool,
                    explicit_order_number,
                    text,
                )
            else:
                provider_call = response.tool_calls[0]
                if expected_tool is not None and provider_call.name != expected_tool:
                    deterministic_selection = True
                    provider_call = _deterministic_tool_call(
                        expected_tool,
                        explicit_order_number,
                        text,
                    )
        else:
            deterministic_selection = explicit_order_number is not None
            provider_call = _deterministic_tool_call(
                expected_tool or "get_order_status",
                explicit_order_number,
                text,
            )
        argument_model = TOOL_ARGUMENT_MODELS.get(provider_call.name)
        if argument_model is None:
            return self._reject_tool_calls(
                calls=response.tool_calls,
                response=response,
                message=message,
                trace=trace,
                reason="The model selected an unsupported order tool.",
                code="tool_not_allowed",
            )

        tool_selection_reason = (
            "Selected deterministically from the explicit order request."
            if deterministic_selection
            else "Selected by the orders model using function calling."
        )
        arguments = dict(provider_call.arguments)
        if explicit_order_number is not None:
            arguments["order_number"] = explicit_order_number
            if provider_call.name == "issue_refund":
                extracted_reason = _refund_reason(text)
                arguments["reason"] = extracted_reason or "Customer requested a refund."
                arguments["amount"] = _refund_amount(text)
                provider_call = LLMToolCall(
                    name=provider_call.name,
                    arguments=arguments,
                    id=provider_call.id,
                )
        idempotency_key, request_hash = _tool_keys(
            f"{message.id}:0",
            provider_call.name,
            arguments,
        )
        existing = self.db.scalar(
            select(ToolCall).where(ToolCall.idempotency_key == idempotency_key)
        )
        if existing is not None:
            if existing.request_hash != request_hash:
                return self._record_idempotency_conflict(
                    existing=existing,
                    trace=trace,
                    provider_call=provider_call,
                    response=response,
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                )
            return _replay_result(existing, response)

        tool_call = ToolCall(
            id=str(uuid.uuid4()),
            agent_trace_id=trace.id,
            tool_name=provider_call.name,
            agent_name="orders",
            request_hash=request_hash,
            idempotency_key=idempotency_key,
            arguments_json=_json(arguments),
            status="pending",
            result_summary="Tool selected; awaiting validated execution.",
            reason=tool_selection_reason,
            attempt_count=0,
            input_tokens=response.tokens.prompt_tokens,
            output_tokens=response.tokens.completion_tokens,
            latency_ms=response.latency_ms,
            started_at=datetime.now(timezone.utc),
        )
        self.db.add(tool_call)
        self.db.commit()
        self.db.refresh(tool_call)

        tool_started_at = time.perf_counter()
        try:
            validated = argument_model.model_validate(arguments).model_dump()
            tools = OrderTools(self.db, memory.customer_id)
            result = self._execute(
                tools=tools,
                tool_name=provider_call.name,
                arguments=validated,
                idempotency_key=idempotency_key,
                tool_call_id=tool_call.id,
            )
        except ValidationError as error:
            return self._finish_denied(
                tool_call=tool_call,
                response=response,
                started_at=tool_started_at,
                code="invalid_arguments",
                reason=_validation_reason(error),
            )
        except OrderToolError as error:
            return self._finish_denied(
                tool_call=tool_call,
                response=response,
                started_at=tool_started_at,
                code=error.code,
                reason=error.reason,
            )
        except (IntegrityError, SQLAlchemyError):
            self.db.rollback()
            return self._finish_failed(
                tool_call_id=tool_call.id,
                response=response,
                started_at=tool_started_at,
                code="database_error",
                reason="The order tool could not complete its database operation.",
            )

        tool_call.status = "success"
        tool_call.result_json = _json(result)
        tool_call.result_summary = _result_summary(provider_call.name, result)
        tool_call.reason = (
            f"{tool_selection_reason} Tool completed after ownership and policy validation."
        )
        tool_call.finished_at = datetime.now(timezone.utc)
        tool_call.latency_ms = response.latency_ms + _elapsed_ms(tool_started_at)
        self.db.commit()
        return {
            "answer": _success_message(provider_call.name, result),
            "citations": [],
            "confidence": 1.0,
            "status": "success",
            "reason": tool_call.reason,
            "tokens": response.tokens.as_dict(),
            "latency_ms": _elapsed_ms(started_at),
            "provider": response.provider,
            "model": response.model,
            "tool_calls": [_tool_call_record(tool_call)],
        }

    def _record_idempotency_conflict(
        self,
        *,
        existing: ToolCall,
        trace: AgentTrace,
        provider_call: Any,
        response: LLMResponse,
        idempotency_key: str,
        request_hash: str,
    ) -> dict[str, Any]:
        reason = "This message already selected a different order action."
        conflict_key = hashlib.sha256(
            f"{idempotency_key}:conflict:{request_hash}".encode("utf-8")
        ).hexdigest()
        conflict = self.db.scalar(
            select(ToolCall).where(ToolCall.idempotency_key == conflict_key)
        )
        if conflict is None:
            now = datetime.now(timezone.utc)
            conflict = ToolCall(
                id=str(uuid.uuid4()),
                agent_trace_id=trace.id,
                tool_name=provider_call.name[:100],
                agent_name="orders",
                request_hash=request_hash,
                idempotency_key=conflict_key,
                arguments_json=_json(provider_call.arguments),
                status="denied",
                result_summary=reason,
                result_json=_json(
                    {"error": "idempotency_conflict", "reason": reason}
                ),
                reason=reason,
                error_code="idempotency_conflict",
                attempt_count=0,
                input_tokens=response.tokens.prompt_tokens,
                output_tokens=response.tokens.completion_tokens,
                latency_ms=response.latency_ms,
                started_at=now,
                finished_at=now,
            )
            self.db.add(conflict)
            self.db.commit()
        return {
            **_safe_reply(
                "This message already triggered a different order action; "
                "no additional action was performed.",
                reason=reason,
            ),
            "tokens": response.tokens.as_dict(),
            "latency_ms": response.latency_ms,
            "provider": response.provider,
            "model": response.model,
            "tool_calls": [
                _tool_call_record(existing),
                _tool_call_record(conflict),
            ],
        }

    def _execute(
        self,
        *,
        tools: OrderTools,
        tool_name: str,
        arguments: dict[str, Any],
        idempotency_key: str,
        tool_call_id: str,
    ) -> dict[str, Any]:
        if tool_name == "get_order_status":
            return tools.get_order_status(arguments["order_number"])
        if tool_name == "issue_refund":
            amount = arguments["amount"]
            if amount is None:
                order_status = tools.get_order_status(arguments["order_number"])
                remaining_minor = order_status["remaining_minor"]
                if remaining_minor <= 0:
                    if order_status["refund_minor"] > 0:
                        raise OrderToolError(
                            "duplicate_refund",
                            "A refund has already been issued for that order; "
                            "no refundable balance remains.",
                        )
                    raise OrderToolError(
                        "no_refundable_balance",
                        "There is no refundable balance remaining for that order.",
                    )
                amount = Decimal(remaining_minor) / Decimal(100)
            return tools.issue_refund(
                order_number=arguments["order_number"],
                amount=amount,
                reason=arguments["reason"],
                idempotency_key=idempotency_key,
                tool_call_id=tool_call_id,
            )
        if tool_name == "update_order":
            return tools.update_order(
                order_number=arguments["order_number"],
                field=arguments["field"],
                value=arguments["value"],
            )
        raise OrderToolError("tool_not_allowed", "The requested order tool is not allowed.")

    def _reject_tool_calls(
        self,
        *,
        calls: list[Any],
        response: LLMResponse,
        message: Message,
        trace: AgentTrace,
        reason: str,
        code: str,
    ) -> dict[str, Any]:
        rows = []
        for index, call in enumerate(calls):
            key, request_hash = _tool_keys(
                f"{message.id}:{index}",
                call.name,
                call.arguments,
            )
            existing = self.db.scalar(
                select(ToolCall).where(ToolCall.idempotency_key == key)
            )
            if existing is not None:
                rows.append(existing)
                continue
            row = ToolCall(
                id=str(uuid.uuid4()),
                agent_trace_id=trace.id,
                tool_name=call.name[:100],
                agent_name="orders",
                request_hash=request_hash,
                idempotency_key=key,
                arguments_json=_json(call.arguments),
                status="denied",
                result_summary=reason,
                result_json=_json({"error": code, "reason": reason}),
                reason=reason,
                error_code=code,
                attempt_count=0,
                input_tokens=response.tokens.prompt_tokens,
                output_tokens=response.tokens.completion_tokens,
                latency_ms=response.latency_ms,
                started_at=datetime.now(timezone.utc),
                finished_at=datetime.now(timezone.utc),
            )
            self.db.add(row)
            rows.append(row)
        self.db.commit()
        return {
            **_safe_reply(reason, reason=reason),
            "tokens": response.tokens.as_dict(),
            "latency_ms": response.latency_ms,
            "provider": response.provider,
            "model": response.model,
            "tool_calls": [_tool_call_record(row) for row in rows],
        }

    def _finish_denied(
        self,
        *,
        tool_call: ToolCall,
        response: LLMResponse,
        started_at: float,
        code: str,
        reason: str,
    ) -> dict[str, Any]:
        self.db.rollback()
        persisted = self.db.get(ToolCall, tool_call.id)
        if persisted is None:
            raise RuntimeError("Tool audit record disappeared after rollback.")
        persisted.status = "denied"
        persisted.error_code = code
        persisted.reason = reason
        persisted.result_summary = reason
        persisted.result_json = _json({"error": code, "reason": reason})
        persisted.finished_at = datetime.now(timezone.utc)
        persisted.latency_ms = response.latency_ms + _elapsed_ms(started_at)
        self.db.commit()
        return {
            **_safe_reply(f"I couldn't complete that order request: {reason}", reason=reason),
            "tokens": response.tokens.as_dict(),
            "latency_ms": response.latency_ms + _elapsed_ms(started_at),
            "provider": response.provider,
            "model": response.model,
            "tool_calls": [_tool_call_record(persisted)],
        }

    def _finish_failed(
        self,
        *,
        tool_call_id: str,
        response: LLMResponse,
        started_at: float,
        code: str,
        reason: str,
    ) -> dict[str, Any]:
        persisted = self.db.get(ToolCall, tool_call_id)
        if persisted is None:
            raise RuntimeError("Tool audit record disappeared after rollback.")
        persisted.status = "failed"
        persisted.error_code = code
        persisted.reason = reason
        persisted.result_summary = reason
        persisted.result_json = _json({"error": code, "reason": reason})
        persisted.finished_at = datetime.now(timezone.utc)
        persisted.latency_ms = response.latency_ms + _elapsed_ms(started_at)
        self.db.commit()
        return {
            **_safe_reply(
                "I couldn't confirm that order action. A human support agent will follow up.",
                reason=reason,
                status="needs_human",
            ),
            "tokens": response.tokens.as_dict(),
            "latency_ms": response.latency_ms + _elapsed_ms(started_at),
            "provider": response.provider,
            "model": response.model,
            "tool_calls": [_tool_call_record(persisted)],
        }


def _tool_keys(
    message_id: str,
    tool_name: str,
    arguments: dict[str, Any],
) -> tuple[str, str]:
    request_hash = hashlib.sha256(
        _json({"tool": tool_name, "arguments": arguments}).encode("utf-8")
    ).hexdigest()
    idempotency_key = hashlib.sha256(
        f"order-tool:{message_id}".encode("utf-8")
    ).hexdigest()
    return idempotency_key, request_hash


def _requested_tool(text: str) -> str:
    if REFUND_NEGATION_PATTERN.search(text):
        return "get_order_status"
    if REFUND_REQUEST_PATTERN.search(text):
        return "issue_refund"
    if STATUS_UPDATE_PATTERN.search(text):
        return "get_order_status"
    if UPDATE_INTENT_PATTERN.search(text):
        return "update_order"
    return "get_order_status"


def is_contextual_refund_followup(text: str) -> bool:
    return CONTEXTUAL_REFUND_PATTERN.search(text) is not None


def _resolve_contextual_order(memory: AgentMemory) -> tuple[str | None, bool]:
    owned_orders = {
        str(order.get("order_number", "")).upper()
        for order in memory.customer_history.get("orders", [])
        if order.get("order_number")
    }

    for message in reversed(memory.conversation_history):
        order_numbers = {
            match.group(1).upper()
            for match in ORDER_NUMBER_PATTERN.finditer(
                str(message.get("content", ""))
            )
        }
        if order_numbers:
            if len(order_numbers) != 1:
                return None, True
            order_number = next(iter(order_numbers))
            return (order_number, False) if order_number in owned_orders else (None, False)

    if len(owned_orders) == 1:
        return next(iter(owned_orders)), False
    return None, len(owned_orders) > 1


def is_over_limit_refund_request(text: str) -> bool:
    amount = _refund_amount(text)
    return (
        _requested_tool(text) == "issue_refund"
        and amount is not None
        and amount > settings.refund_limit_gbp
    )


def _deterministic_tool_call(
    tool_name: str,
    order_number: str,
    text: str,
) -> LLMToolCall:
    arguments: dict[str, Any] = {"order_number": order_number}
    if tool_name == "issue_refund":
        arguments["amount"] = _refund_amount(text)
        arguments["reason"] = _refund_reason(text) or "Customer requested a refund."
    return LLMToolCall(name=tool_name, arguments=arguments)


def _refund_amount(text: str) -> Decimal | None:
    without_order = ORDER_NUMBER_PATTERN.sub("", text)
    match = re.search(
        r"(?:£\s*|GBP\s*)(\d+(?:[.,]\d{1,2})?)|"
        r"(\d+(?:[.,]\d{1,2})?)\s*(?:GBP|pounds?)\b",
        without_order,
        re.IGNORECASE,
    )
    if match is None:
        return None
    value = next(group for group in match.groups() if group is not None)
    return Decimal(value.replace(",", "."))


def _refund_reason(text: str) -> str | None:
    reason = ORDER_NUMBER_PATTERN.sub("", text)
    reason = re.sub(
        r"^\s*(?:please\s+)?(?:i\s+(?:want|need|would like)\s+)?"
        r"(?:to\s+)?(?:request\s+)?(?:a\s+)?refund"
        r"(?:\s+(?:for|on))?(?:\s+order)?",
        "",
        reason,
        flags=re.IGNORECASE,
    )
    reason = re.sub(r"\b(?:again|please)\b", "", reason, flags=re.IGNORECASE)
    reason = re.sub(r"^\s*(?:because|as|since)\s+", "", reason, flags=re.IGNORECASE)
    reason = reason.strip(" ,.;:-")
    if not reason or not re.search(r"[A-Za-z]{3}", reason):
        return None
    return reason[:500]


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _safe_reply(
    answer: str,
    *,
    reason: str,
    status: str = "fallback",
) -> dict[str, Any]:
    return {
        "answer": answer,
        "citations": [],
        "confidence": 0.0,
        "status": status,
        "reason": reason,
        "tokens": {"prompt": 0, "completion": 0, "total": 0},
        "latency_ms": 0,
        "tool_calls": [],
    }


def _success_message(tool_name: str, result: dict[str, Any]) -> str:
    if tool_name == "get_order_status":
        answer = (
            f"Order {result['order_number']} is {result['status']}. "
            f"Payment status: {result['payment_status']}."
        )
        if result["tracking_number"]:
            answer += (
                f" Tracking: {result['tracking_number']} "
                f"({result['carrier'] or 'carrier not listed'})."
            )
        return answer
    if tool_name == "issue_refund":
        amount = Decimal(result["amount_minor"]) / 100
        return (
            f"A refund of £{amount:.2f} was recorded for order "
            f"{result['order_number']}."
        )
    return (
        f"Order {result['order_number']} was updated: "
        f"{result['field']} is now {result['value']}."
    )


def _result_summary(tool_name: str, result: dict[str, Any]) -> str:
    if tool_name == "get_order_status":
        return f"Order {result['order_number']} status: {result['status']}."
    if tool_name == "issue_refund":
        return (
            f"Refund recorded for order {result['order_number']}: "
            f"{result['amount_minor']} {result['currency']} minor units."
        )
    return f"Order {result['order_number']} updated: {result['field']}."


def _tool_call_record(tool_call: ToolCall) -> dict[str, Any]:
    return {
        "id": tool_call.id,
        "agent": tool_call.agent_name,
        "tool": tool_call.tool_name,
        "arguments": json.loads(tool_call.arguments_json),
        "result": (
            json.loads(tool_call.result_json)
            if tool_call.result_json
            else None
        ),
        "reason": tool_call.reason,
        "status": tool_call.status,
        "input_tokens": tool_call.input_tokens,
        "output_tokens": tool_call.output_tokens,
        "latency_ms": tool_call.latency_ms,
    }


def _validation_reason(error: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
        for item in error.errors()
    )


def _replay_result(tool_call: ToolCall, response: LLMResponse) -> dict[str, Any]:
    if tool_call.status == "success" and tool_call.result_json:
        result = json.loads(tool_call.result_json)
        return {
            "answer": _success_message(tool_call.tool_name, result),
            "citations": [],
            "confidence": 1.0,
            "status": "success",
            "reason": "Replayed the prior result for the same idempotency key.",
            "tokens": response.tokens.as_dict(),
            "latency_ms": response.latency_ms,
            "provider": response.provider,
            "model": response.model,
            "tool_calls": [_tool_call_record(tool_call)],
        }
    return {
        **_safe_reply(
            "This order request is already being processed or was previously denied.",
            reason=tool_call.reason or "Idempotency key has already been used.",
        ),
        "tool_calls": [_tool_call_record(tool_call)],
    }


def _elapsed_ms(started_at: float) -> int:
    return round((time.perf_counter() - started_at) * 1000)
