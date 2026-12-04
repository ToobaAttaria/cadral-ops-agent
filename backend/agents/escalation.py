import re
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from backend.agents.memory import AgentMemory
from backend.db.models import Conversation, Customer, Escalation
from backend.outbox import send_alert


ESCALATION_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "identity_theft",
        re.compile(
            r"\b(?:identity theft|stolen identity|"
            r"(?:using|used|stealing|stole)\s+(?:my|their|someone's)\s+identity|"
            r"impersonat\w*)\b",
            re.IGNORECASE,
        ),
        "critical",
    ),
    (
        "data_breach",
        re.compile(
            r"\b(?:data breach|privacy incident|unauthori[sz]ed access|"
            r"personal (?:data|information|records?)\b.{0,45}"
            r"\b(?:leak(?:ed)?|expos(?:ed|ure)|disclos(?:ed|ure)|accessed)|"
            r"(?:leak(?:ed)?|expos(?:ed|ure)|disclos(?:ed|ure)|accessed)"
            r"\b.{0,45}\b(?:personal|customer|account)"
            r"\s+(?:data|information|records?))\b",
            re.IGNORECASE,
        ),
        "critical",
    ),
    (
        "fraud",
        re.compile(
            r"\b(fraud|scam|stolen|unauthori[sz]ed charge|chargeback|"
            r"someone used my (card|account))\b",
            re.IGNORECASE,
        ),
        "critical",
    ),
    (
        "legal_threat",
        re.compile(
            r"\b(sue|lawyer|solicitor|legal action|legal counsel|legal advice|"
            r"court|trading standards|ombudsman|report you to)\b",
            re.IGNORECASE,
        ),
        "high",
    ),
    (
        "safety",
        re.compile(
            r"\b(unsafe|dangerous|injur(?:y|ed)|hurt|fire hazard|"
            r"safety risk|allergic reaction)\b",
            re.IGNORECASE,
        ),
        "critical",
    ),
    (
        "angry",
        re.compile(
            r"\b(angry|furious|enraged|fed up|outraged|unacceptable|"
            r"appalling|disgusting|livid|threat(?:en|ening)|"
            r"never buying from you again)\b",
            re.IGNORECASE,
        ),
        "high",
    ),
    (
        "harassment",
        re.compile(
            r"\b(?:harass\w*|stalk\w*|repeated unwanted contact|"
            r"threatening messages|targeted abuse)\b",
            re.IGNORECASE,
        ),
        "high",
    ),
    (
        "vulnerable_customer",
        re.compile(
            r"\b(?:vulnerable (?:adult|customer|person|relative)|"
            r"(?:elderly|aging|ageing) (?:parent|relative|customer)|"
            r"dementia|cognitive impairment|financial abuse|"
            r"coerc(?:ion|ed)|exploitation)\b",
            re.IGNORECASE,
        ),
        "high",
    ),
    (
        "human_request",
        re.compile(
            r"\b(?:speak|talk|connect|transfer|put me through)\b.{0,50}"
            r"\b(?:human|person|agent|representative|supervisor|manager)\b|"
            r"\b(?:need|want|request|please).{0,40}"
            r"\b(?:a human|a person|a live agent|a representative|"
            r"a supervisor|a manager)\b",
            re.IGNORECASE,
        ),
        "high",
    ),
)
VERY_NEGATIVE_TERMS = {
    "awful",
    "disappointed",
    "hate",
    "horrible",
    "pathetic",
    "terrible",
    "worst",
}


@dataclass(frozen=True)
class EscalationSignal:
    reason: str
    priority: str


def detect_escalation(text: str) -> EscalationSignal | None:
    for reason, pattern, priority in ESCALATION_PATTERNS:
        if pattern.search(text):
            return EscalationSignal(reason=reason, priority=priority)
    negative_count = len(
        {word.casefold() for word in re.findall(r"\b[\w']+\b", text)}
        & VERY_NEGATIVE_TERMS
    )
    if negative_count >= 2:
        return EscalationSignal(reason="very_negative_sentiment", priority="high")
    return None


class EscalationAgent:
    def __init__(self, db: Session) -> None:
        self.db = db

    def reply(
        self,
        *,
        text: str,
        memory: AgentMemory,
        conversation: Conversation,
        reason: str | None = None,
        priority: str | None = None,
    ) -> tuple[dict[str, Any], Escalation]:
        signal = detect_escalation(text)
        selected_reason = reason or (signal.reason if signal else "human_review")
        selected_priority = priority or (signal.priority if signal else "normal")
        summary = _summary(text, memory)
        escalation = Escalation(
            id=str(uuid.uuid4()),
            conversation_id=conversation.id,
            customer_id=memory.customer_id,
            reason=selected_reason,
            summary=summary,
            priority=selected_priority,
            status="open",
        )
        conversation.status = "escalated"
        self.db.add(escalation)
        self.db.flush()
        customer = (
            self.db.get(Customer, memory.customer_id)
            if memory.customer_id
            else None
        )
        alert_id = send_alert(
            "escalation",
            {
                "customer": (
                    customer.email or customer.display_name
                    if customer
                    else memory.customer_id or "Unidentified customer"
                ),
                "channel": conversation.channel,
                "summary": summary,
                "conversation_id": conversation.id,
            },
            idempotency_key=f"escalation:{escalation.id}",
            session=self.db,
            deliver=False,
        )
        return (
            {
                "answer": (
                    "I'm sorry you're dealing with this. A human support team member "
                    "will follow up with you."
                ),
                "citations": [],
                "confidence": 1.0 if signal else 0.9,
                "status": "needs_human",
                "reason": selected_reason,
                "tokens": {"prompt": 0, "completion": 0, "total": 0},
                "latency_ms": 0,
                "tool_calls": [],
                "alert_outbox_id": alert_id,
            },
            escalation,
        )


def _summary(text: str, memory: AgentMemory) -> str:
    earlier_messages = [
        item["content"][:180]
        for item in memory.conversation_history[:-1]
        if item["role"] == "customer"
    ][-2:]
    subject = " | ".join(earlier_messages + [text.strip()[:240]])
    return f"Customer requested human follow-up: {subject}"[:500]
