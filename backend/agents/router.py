import json
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.config import settings
from backend.llm.client import LLMClient, LLMClientError, LLMResponse
from backend.agents.memory import AgentMemory


ROUTE_CONFIDENCE_THRESHOLD = 0.75


class RouteDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    intent: Literal["support", "orders", "escalation"]
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1, max_length=500)


@dataclass(frozen=True)
class RouterResult:
    decision: RouteDecision
    response: LLMResponse


class RouterError(RuntimeError):
    def __init__(self, message: str, response: LLMResponse | None = None) -> None:
        super().__init__(message)
        self.response = response


class RouterAgent:
    def __init__(self, llm_client: LLMClient | None = None) -> None:
        self.llm_client = llm_client

    def route(self, text: str, memory: AgentMemory) -> RouterResult:
        if settings.router_mode == "finetuned":
            raise RouterError("Fine-tuned routing is reserved for Phase 5.")
        if settings.router_mode != "api":
            raise RouterError("ROUTER_MODE must be 'api' or 'finetuned'.")

        messages = [
            {
                "role": "system",
                "content": (
                    "Classify the customer message as exactly one intent: support, "
                    "orders, or escalation. Escalate anger, legal threats, safety "
                    "issues, chargebacks, fraud, or very negative sentiment. Use the "
                    "provided memory only to resolve context. Return only JSON with "
                    "keys intent, confidence (0 to 1), and reason. Do not answer the "
                    "customer or invent order facts."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "message": text,
                        "memory": memory.as_prompt_context(),
                    },
                    ensure_ascii=False,
                ),
            },
        ]
        try:
            response = (self.llm_client or LLMClient()).generate(
                messages,
                temperature=0.0,
            )
        except (LLMClientError, ValueError) as error:
            raise RouterError("Router API request failed.") from error

        try:
            decision = RouteDecision.model_validate(json.loads(response.text))
        except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as error:
            raise RouterError("Router returned invalid intent JSON.", response) from error
        return RouterResult(decision=decision, response=response)
