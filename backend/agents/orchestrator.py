import json
import logging
import re
import time
import uuid
from dataclasses import replace
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from backend.agents.escalation import EscalationAgent, EscalationSignal, detect_escalation
from backend.agents.memory import (
    ConversationAccessError,
    IncomingMessage,
    SharedMemory,
)
from backend.agents.orders import (
    OrdersAgent,
    is_contextual_refund_followup,
    is_over_limit_refund_request,
)
from backend.agents.router import (
    ROUTE_CONFIDENCE_THRESHOLD,
    RouteDecision,
    RouterAgent,
    RouterError,
    RouterResult,
)
from backend.agents.support import SupportAgent
from backend.config import settings
from backend.db.database import SessionLocal
from backend.db.models import (
    AgentTrace,
    Escalation,
    ToolCall,
    utc_now,
)
from backend.feedback.learning import (
    read_approved_prompt_rules,
    retrieve_past_corrections,
)
from backend.llm.client import LLMClient, LLMClientError, LLMResponse
from backend.outbox import process_outbox_item, send_alert
from backend.reports.metrics import estimate_token_cost_minor


LOGGER = logging.getLogger(__name__)
ORDER_NUMBER_PATTERN = re.compile(r"\bCAD-UK-[0-9]{6}\b", re.IGNORECASE)
ORDER_OPERATION_PATTERN = re.compile(
    r"\b(?:request|submit|issue|process|want|need)\b[^.!?]{0,40}\brefund\b|"
    r"\brefund\s+me\b|"
    r"\b(?:cancel|change|update)\s+(?:my\s+)?"
    r"(?:order|purchase|delivery|address|contact|phone)\b|"
    r"\b(?:check|track|find|look\s+up)\s+(?:the\s+)?"
    r"(?:status|order|package|tracking)\b|"
    r"\b(?:where\s+is|has)\s+my\s+(?:order|package)\b",
    re.IGNORECASE,
)


class AgentOrchestrator:
    def __init__(
        self,
        db: Session,
        *,
        router: RouterAgent | None = None,
        support: SupportAgent | None = None,
        orders_llm_client: LLMClient | None = None,
        deliver_alerts: bool = True,
    ) -> None:
        self.db = db
        self.memory_service = SharedMemory(db)
        self.router = router or RouterAgent()
        self.support = support or SupportAgent()
        self.orders_llm_client = orders_llm_client
        self.deliver_alerts = deliver_alerts

    def handle_message(
        self,
        channel: str,
        customer_email_or_id: str | None,
        text: str,
        conversation_id: str | None = None,
        *,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        total_started_at = time.perf_counter()
        incoming = self.memory_service.begin_message(
            channel=channel,
            customer_email_or_id=customer_email_or_id,
            text=text,
            conversation_id=conversation_id,
            idempotency_key=idempotency_key,
        )
        if not incoming.created:
            return self._duplicate_result(incoming)

        router_trace = self._start_trace(
            incoming,
            route="unknown",
            specialist="router",
        )
        router_started_at = time.perf_counter()
        router_result: RouterResult | None = None
        router_error: RouterError | None = None
        fallback_reason: dict[str, Any] | None = None
        try:
            router_result = self.router.route(text, incoming.memory)
            decision = router_result.decision
            risk_signal = detect_escalation(text)
            route, route_reason, priority = _select_route(
                decision,
                risk_signal,
                text,
            )
            response = router_result.response
            _finish_trace(
                router_trace,
                route=route,
                confidence=decision.confidence,
                status="success" if route == decision.intent else "fallback",
                reason=route_reason,
                response=response,
                elapsed_ms=_elapsed_ms(router_started_at),
            )
        except RouterError as error:
            router_error = error
            fallback_reason = _fallback_reason(error)
            decision = None
            risk_signal = detect_escalation(text)
            malformed_router_output = "invalid intent JSON" in str(error)
            over_limit_refund = is_over_limit_refund_request(text)
            contextual_refund = is_contextual_refund_followup(text)
            route = (
                "escalation"
                if risk_signal
                else "orders"
                if over_limit_refund or contextual_refund
                else "support"
                if malformed_router_output
                else "clarification"
            )
            route_reason = (
                "Router failed; handing off because a safety risk was detected."
                if risk_signal
                else "Router failed; applying the deterministic over-limit refund refusal."
                if over_limit_refund
                else "Router failed; applying the deterministic refund follow-up route."
                if contextual_refund
                else "Router output was invalid; using the safe support route."
                if malformed_router_output
                else "Router failed; asking the customer to clarify their request."
            )
            priority = risk_signal.priority if risk_signal else "normal"
            _finish_trace(
                router_trace,
                route=route,
                confidence=0.0,
                status="fallback",
                reason=(
                    f"{route_reason} {fallback_reason['type']}: "
                    f"{fallback_reason['message']}"
                ),
                response=error.response,
                elapsed_ms=_elapsed_ms(router_started_at),
            )

        specialist_trace = self._start_trace(
            incoming,
            route=route,
            specialist=route,
            confidence=decision.confidence if decision else 0.0,
        )
        specialist_started_at = time.perf_counter()
        escalation_row = None
        try:
            specialist_memory = incoming.memory
            if route in {"support", "orders"}:
                specialist_memory = replace(
                    incoming.memory,
                    past_corrections=retrieve_past_corrections(
                        self.db,
                        route=route,
                        message=text,
                    ),
                    approved_prompt_rules=read_approved_prompt_rules(),
                )
            if route == "support":
                result = self.support.reply(text, specialist_memory)
            elif route == "orders":
                result = OrdersAgent(
                    self.db,
                    llm_client=self.orders_llm_client,
                ).reply(
                    text=text,
                    memory=specialist_memory,
                    message=incoming.message,
                    trace=specialist_trace,
                )
            elif route == "clarification":
                result = {
                    "answer": (
                        "Could you clarify what you need help with? I can help "
                        "with an order, company policy, or another question."
                    ),
                    "citations": [],
                    "confidence": decision.confidence if decision else 0.0,
                    "status": "clarification",
                    "reason": route_reason,
                    "tokens": {"prompt": 0, "completion": 0, "total": 0},
                    "latency_ms": _elapsed_ms(specialist_started_at),
                }
            else:
                result, escalation_row = EscalationAgent(self.db).reply(
                    text=text,
                    memory=incoming.memory,
                    conversation=incoming.conversation,
                    reason=(
                        risk_signal.reason
                        if risk_signal
                        else "router_requested_escalation"
                        if decision and decision.intent == "escalation"
                        else "low_confidence"
                        if decision
                        else "router_failure"
                    ),
                    priority=priority,
                )
            _finish_specialist_trace(
                specialist_trace,
                route=route,
                result=result,
                elapsed_ms=_elapsed_ms(specialist_started_at),
            )
        except Exception as error:
            self.db.rollback()
            fallback_reason = _fallback_reason(error)
            LOGGER.error(
                "Specialist failed (%s); escalating safely",
                type(error).__name__,
                extra={
                    "conversation_id": incoming.conversation.id,
                    "message_id": incoming.message.id,
                    "specialist": route,
                },
            )
            send_alert(
                "agent_failure",
                {
                    "component": route,
                    "error_type": type(error).__name__,
                    "conversation_id": incoming.conversation.id,
                },
                idempotency_key=(
                    f"agent-failure:{incoming.message.id}:{route}"
                ),
                session=self.db,
                session_factory=sessionmaker(
                    bind=self.db.get_bind(),
                    expire_on_commit=False,
                ),
                deliver=self.deliver_alerts,
            )
            specialist_trace = self._mark_trace_failed(
                specialist_trace,
                route=route,
                fallback_reason=fallback_reason,
                started_at=specialist_started_at,
            )
            fallback_trace = self._start_trace(
                incoming,
                route="escalation",
                specialist="escalation",
                confidence=0.0,
            )
            fallback_started_at = time.perf_counter()
            result, escalation_row = EscalationAgent(self.db).reply(
                text=text,
                memory=incoming.memory,
                conversation=incoming.conversation,
                reason="specialist_failure",
                priority="high",
            )
            result["reason"] = (
                "A specialist failed; the request was handed off for human review."
            )
            _finish_specialist_trace(
                fallback_trace,
                route="escalation",
                result=result,
                elapsed_ms=_elapsed_ms(fallback_started_at),
            )

        alert_outbox_id = result.pop("alert_outbox_id", None)
        self.db.commit()
        if self.deliver_alerts and isinstance(alert_outbox_id, str):
            factory = sessionmaker(
                bind=self.db.get_bind(),
                expire_on_commit=False,
            )
            process_outbox_item(alert_outbox_id, session_factory=factory)
        assistant_message = self.memory_service.save_assistant_message(
            conversation=incoming.conversation,
            source_message=incoming.message,
            text=str(result["answer"]),
            status=str(result.get("status", "success")),
        )
        trace_rows = list(
            self.db.scalars(
                select(AgentTrace)
                .where(AgentTrace.message_id == incoming.message.id)
                .order_by(AgentTrace.created_at, AgentTrace.id)
            )
        )
        tool_calls = list(
            self.db.scalars(
                select(ToolCall)
                .join(AgentTrace, ToolCall.agent_trace_id == AgentTrace.id)
                .where(AgentTrace.message_id == incoming.message.id)
                .order_by(ToolCall.started_at, ToolCall.id)
            )
        )
        return {
            "conversation_id": incoming.conversation.id,
            "message_id": assistant_message.id,
            "route": route,
            "reply": {
                "text": assistant_message.content,
                "citations": result.get("citations", []),
                "confidence": result.get("confidence", 0.0),
                "status": result.get("status", "success"),
            },
            "trace": {
                "steps": [_trace_record(item) for item in trace_rows],
                "tool_calls": [_tool_call_record(item) for item in tool_calls],
                "tokens": _sum_tokens(trace_rows),
                "latency_ms": _elapsed_ms(total_started_at),
                "escalation_id": escalation_row.id if escalation_row else None,
                "router_error": str(router_error) if router_error else None,
                "fallback_reason": fallback_reason,
            },
        }

    def _start_trace(
        self,
        incoming: IncomingMessage,
        *,
        route: str,
        specialist: str,
        confidence: float | None = None,
    ) -> AgentTrace:
        trace = AgentTrace(
            id=str(uuid.uuid4()),
            conversation_id=incoming.conversation.id,
            message_id=incoming.message.id,
            router_agent="api-router-v1",
            route=route,
            specialist=specialist,
            route_confidence=confidence,
            provider=settings.llm_provider,
            status="pending",
            started_at=utc_now(),
            created_at=utc_now(),
            reason_summary=f"{specialist} step started.",
        )
        self.db.add(trace)
        self.db.commit()
        self.db.refresh(trace)
        return trace

    def _mark_trace_failed(
        self,
        trace: AgentTrace,
        *,
        route: str,
        fallback_reason: dict[str, Any],
        started_at: float,
    ) -> AgentTrace:
        trace = self.db.get(AgentTrace, trace.id)
        if trace is None:
            raise RuntimeError("Agent trace disappeared after specialist failure.")
        trace.route = route
        trace.status = "failed"
        trace.finished_at = utc_now()
        trace.latency_ms = _elapsed_ms(started_at)
        trace.reason_summary = (
            f"Specialist failed; fallback_reason={fallback_reason['type']}: "
            f"{fallback_reason['message']}"
        )[:1000]
        self.db.commit()
        return trace

    def _duplicate_result(self, incoming: IncomingMessage) -> dict[str, Any]:
        reply = incoming.prior_reply
        traces = list(
            self.db.scalars(
                select(AgentTrace)
                .where(AgentTrace.message_id == incoming.message.id)
                .order_by(AgentTrace.created_at, AgentTrace.id)
            )
        )
        if reply is None:
            return {
                "conversation_id": incoming.conversation.id,
                "message_id": incoming.message.id,
                "route": "unknown",
                "reply": {
                    "text": "This message is already being processed.",
                    "citations": [],
                    "confidence": 0.0,
                    "status": "processing",
                },
                "trace": {
                    "steps": [_trace_record(item) for item in traces],
                    "tool_calls": [],
                    "tokens": _sum_tokens(traces),
                    "latency_ms": 0,
                    "escalation_id": None,
                    "fallback_reason": None,
                },
            }
        reply_trace = next(
            (trace for trace in reversed(traces) if trace.specialist != "router"),
            None,
        )
        escalation = self.db.scalar(
            select(Escalation)
            .where(
                Escalation.conversation_id == incoming.conversation.id,
                Escalation.created_at >= incoming.message.created_at,
            )
            .order_by(Escalation.created_at.desc())
        )
        tool_calls = list(
            self.db.scalars(
                select(ToolCall)
                .join(AgentTrace, ToolCall.agent_trace_id == AgentTrace.id)
                .where(AgentTrace.message_id == incoming.message.id)
            )
        )
        return {
            "conversation_id": incoming.conversation.id,
            "message_id": reply.id,
            "route": reply_trace.route if reply_trace else "unknown",
            "reply": {
                "text": reply.content,
                "citations": (
                    json.loads(reply_trace.citations_json or "[]")
                    if reply_trace
                    else []
                ),
                "confidence": (
                    reply_trace.route_confidence
                    if reply_trace and reply_trace.route_confidence is not None
                    else 0.0
                ),
                "status": (
                    "needs_human"
                    if reply_trace and reply_trace.status == "human_review"
                    else "fallback"
                    if reply_trace and reply_trace.status == "fallback"
                    else "success"
                ),
            },
            "trace": {
                "steps": [_trace_record(item) for item in traces],
                "tool_calls": [_tool_call_record(item) for item in tool_calls],
                "tokens": _sum_tokens(traces),
                "latency_ms": 0,
                "escalation_id": escalation.id if escalation else None,
                "router_error": None,
                "fallback_reason": None,
            },
        }


def handle_message(
    channel: str,
    customer_email_or_id: str | None,
    text: str,
    conversation_id: str | None = None,
    *,
    session: Session | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    owns_session = session is None
    db = session or SessionLocal()
    try:
        return AgentOrchestrator(db).handle_message(
            channel,
            customer_email_or_id,
            text,
            conversation_id,
            idempotency_key=idempotency_key,
        )
    except ConversationAccessError:
        db.rollback()
        raise
    except LookupError:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise
    finally:
        if owns_session:
            db.close()


def _select_route(
    decision: RouteDecision,
    risk_signal: EscalationSignal | None,
    text: str,
) -> tuple[str, str, str]:
    if risk_signal is not None:
        return (
            "escalation",
            f"Safety override: {risk_signal.reason}.",
            risk_signal.priority,
        )
    if is_over_limit_refund_request(text):
        return (
            "orders",
            "Deterministic safety rule: the requested refund exceeds the self-service limit.",
            "normal",
        )
    if is_contextual_refund_followup(text):
        return (
            "orders",
            "Deterministic order follow-up route; resolving the referenced customer order.",
            "normal",
        )
    if decision.intent == "escalation":
        if decision.confidence >= ROUTE_CONFIDENCE_THRESHOLD:
            return (
                "escalation",
                "The router requested escalation with sufficient confidence.",
                "high",
            )
        return (
            "clarification",
            "Router confidence was too low to escalate; asking the customer to clarify.",
            "normal",
        )
    if decision.confidence < ROUTE_CONFIDENCE_THRESHOLD:
        return (
            "clarification",
            "Router confidence was below 0.75; asking the customer to clarify.",
            "normal",
        )
    if (
        decision.intent == "orders"
        and not ORDER_NUMBER_PATTERN.search(text)
        and not ORDER_OPERATION_PATTERN.search(text)
    ):
        return (
            "support",
            "The message asks for general information, not an order operation.",
            "normal",
        )
    return decision.intent, decision.reason, "normal"


def _finish_trace(
    trace: AgentTrace,
    *,
    route: str,
    confidence: float,
    status: str,
    reason: str,
    response: LLMResponse | None,
    elapsed_ms: int,
) -> None:
    trace.route = route
    trace.route_confidence = confidence
    trace.status = status
    trace.reason_summary = reason[:1000]
    trace.finished_at = utc_now()
    trace.latency_ms = response.latency_ms if response else elapsed_ms
    if response is not None:
        trace.provider = response.provider
        trace.model_name = response.model
        trace.input_tokens = response.tokens.prompt_tokens
        trace.output_tokens = response.tokens.completion_tokens
    estimated_cost = estimate_token_cost_minor(
        trace.provider,
        trace.input_tokens,
        trace.output_tokens,
    )
    trace.estimated_cost_available = estimated_cost is not None
    if estimated_cost is not None:
        trace.estimated_cost_minor = estimated_cost


def _finish_specialist_trace(
    trace: AgentTrace,
    *,
    route: str,
    result: dict[str, Any],
    elapsed_ms: int,
) -> None:
    trace.route = route
    status = result.get("status", "success")
    trace.status = (
        "human_review"
        if status == "needs_human"
        else "clarification"
        if status == "clarification"
        else "fallback"
        if status == "fallback"
        else "success"
    )
    trace.reason_summary = str(result.get("reason", "Specialist completed."))[:1000]
    if result.get("confidence") is not None:
        trace.route_confidence = float(result["confidence"])
    trace.citations_json = json.dumps(
        result.get("citations", []),
        ensure_ascii=False,
    )
    trace.finished_at = utc_now()
    trace.latency_ms = int(result.get("latency_ms") or elapsed_ms)
    tokens = result.get("tokens") or {}
    trace.input_tokens = tokens.get("prompt")
    trace.output_tokens = tokens.get("completion")
    trace.provider = result.get("provider")
    trace.model_name = result.get("model")
    estimated_cost = estimate_token_cost_minor(
        trace.provider,
        trace.input_tokens,
        trace.output_tokens,
    )
    trace.estimated_cost_available = estimated_cost is not None
    if estimated_cost is not None:
        trace.estimated_cost_minor = estimated_cost


def _trace_record(trace: AgentTrace) -> dict[str, Any]:
    return {
        "id": trace.id,
        "agent": trace.specialist,
        "route": trace.route,
        "status": trace.status,
        "reason": trace.reason_summary,
        "input_tokens": trace.input_tokens,
        "output_tokens": trace.output_tokens,
        "latency_ms": trace.latency_ms,
        "provider": trace.provider,
        "model": trace.model_name,
    }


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
        "tokens": {
            "prompt": tool_call.input_tokens,
            "completion": tool_call.output_tokens,
        },
        "latency_ms": tool_call.latency_ms,
        "status": tool_call.status,
    }


def _sum_tokens(traces: list[AgentTrace]) -> dict[str, int]:
    prompt = sum(trace.input_tokens or 0 for trace in traces)
    completion = sum(trace.output_tokens or 0 for trace in traces)
    return {
        "prompt": prompt,
        "completion": completion,
        "total": prompt + completion,
    }


def _elapsed_ms(started_at: float) -> int:
    return round((time.perf_counter() - started_at) * 1000)


def _fallback_reason(error: Exception) -> dict[str, Any]:
    reason: dict[str, Any] = {
        "type": type(error).__name__,
        "message": _safe_exception_message(error),
    }
    if isinstance(error, RouterError) and error.__cause__ is not None:
        cause = error.__cause__
        reason["cause"] = {
            "type": type(cause).__name__,
            "message": _safe_exception_message(cause),
        }
    return reason


def _safe_exception_message(error: BaseException) -> str:
    if isinstance(error, (RouterError, LLMClientError)):
        return str(error)[:200]
    if isinstance(error, ValueError):
        return "Invalid router configuration or response."
    return "Specialist execution failed."
