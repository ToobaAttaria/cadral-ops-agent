import json
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.config import settings
from backend.llm.client import (
    LLMClient,
    LLMClientError,
    LLMResponse,
    TokenUsage,
)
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
            client = self.llm_client or LLMClient()
            response = client.generate(
                messages,
                temperature=0.0,
                max_tokens=1024,
            )
        except (LLMClientError, ValueError) as error:
            raise RouterError("Router API request failed.") from error

        responses = [response]
        try:
            decision = _parse_route_decision(response.text)
        except (json.JSONDecodeError, ValidationError, TypeError, ValueError):
            retry_messages = [
                *messages,
                {"role": "assistant", "content": response.text},
                {
                    "role": "user",
                    "content": (
                        "The previous response was not a valid JSON object matching "
                        "the required schema. Return exactly one valid JSON object "
                        "with intent, confidence, and reason; do not add prose."
                    ),
                },
            ]
            try:
                response = client.generate(
                    retry_messages,
                    temperature=0.0,
                    max_tokens=1024,
                )
            except (LLMClientError, ValueError) as error:
                raise RouterError("Router API retry failed.") from error
            responses.append(response)
            try:
                decision = _parse_route_decision(response.text)
            except (
                json.JSONDecodeError,
                ValidationError,
                TypeError,
                ValueError,
            ) as error:
                raise RouterError(
                    "Router returned invalid intent JSON after one retry.",
                    _combine_responses(responses),
                ) from error
            response = _combine_responses(responses)
        return RouterResult(decision=decision, response=response)


def _parse_route_decision(text: str) -> RouteDecision:
    last_error: json.JSONDecodeError | ValidationError | None = None
    start = text.find("{")
    while start >= 0:
        depth = 0
        in_string = False
        escaped = False
        for end in range(start, len(text)):
            char = text[end]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
                continue
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return RouteDecision.model_validate(
                            json.loads(text[start : end + 1])
                        )
                    except (json.JSONDecodeError, ValidationError) as error:
                        last_error = error
                    break
        start = text.find("{", start + 1)
    if last_error is not None:
        raise last_error
    raise json.JSONDecodeError("No valid JSON object found.", text, 0)


def _combine_responses(responses: list[LLMResponse]) -> LLMResponse:
    if len(responses) == 1:
        return responses[0]
    prompt_tokens = [item.tokens.prompt_tokens for item in responses]
    completion_tokens = [item.tokens.completion_tokens for item in responses]
    total_tokens = [item.tokens.total_tokens for item in responses]
    return LLMResponse(
        text=responses[-1].text,
        tokens=TokenUsage(
            prompt_tokens=(
                sum(value for value in prompt_tokens if value is not None)
                if any(value is not None for value in prompt_tokens)
                else None
            ),
            completion_tokens=(
                sum(value for value in completion_tokens if value is not None)
                if any(value is not None for value in completion_tokens)
                else None
            ),
            total_tokens=(
                sum(value for value in total_tokens if value is not None)
                if any(value is not None for value in total_tokens)
                else None
            ),
        ),
        latency_ms=sum(item.latency_ms for item in responses),
        tool_calls=responses[-1].tool_calls,
        model=responses[-1].model,
        provider=responses[-1].provider,
    )
