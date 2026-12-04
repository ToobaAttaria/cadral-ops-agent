import json
import logging
import threading
import time
import uuid
from dataclasses import dataclass, replace
from typing import Any

from groq import APIConnectionError, APIStatusError, Groq
from requests.exceptions import ConnectionError as RequestsConnectionError
from requests.exceptions import Timeout as RequestsTimeout

from backend.config import settings


LOGGER = logging.getLogger(__name__)
MAX_RETRIES = 3
INITIAL_BACKOFF_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 10.0
_REQUEST_THROTTLE_LOCK = threading.Lock()
_LAST_REQUEST_STARTED: dict[str, float] = {}
DEFAULT_MODELS = {
    "groq": "llama-3.3-70b-versatile",
    "gemini": "gemini-2.5-flash",
}


class LLMClientError(RuntimeError):
    """A provider request could not be completed safely."""


class _RetryableProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None

    def as_dict(self) -> dict[str, int | None]:
        return {
            "prompt": self.prompt_tokens,
            "completion": self.completion_tokens,
            "total": self.total_tokens,
        }


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]
    id: str | None = None


@dataclass(frozen=True)
class LLMResponse:
    text: str
    tokens: TokenUsage
    latency_ms: int
    tool_calls: list[ToolCall]
    model: str
    provider: str


def _throttle_request(provider: str, minimum_interval: float) -> None:
    if minimum_interval <= 0:
        return
    with _REQUEST_THROTTLE_LOCK:
        now = time.monotonic()
        last_started = _LAST_REQUEST_STARTED.get(provider)
        if last_started is not None:
            delay = minimum_interval - (now - last_started)
            if delay > 0:
                time.sleep(delay)
                now = time.monotonic()
        _LAST_REQUEST_STARTED[provider] = now


def _root_provider_error_type(error: BaseException) -> str:
    current = error
    seen: set[int] = set()
    while id(current) not in seen:
        seen.add(id(current))
        cause = current.__cause__ or current.__context__
        if cause is None:
            return type(current).__name__
        current = cause
    return type(current).__name__


class LLMClient:
    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        timeout_seconds: float | None = None,
        *,
        queue_failed_calls: bool = True,
        max_retries: int = MAX_RETRIES,
    ) -> None:
        self.provider = (provider or settings.llm_provider).strip().lower()
        self.model = (
            model or settings.llm_model or DEFAULT_MODELS.get(self.provider, "")
        ).strip()
        self.timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else settings.llm_timeout_seconds
        )
        if max_retries < 0:
            raise ValueError("LLM max_retries must not be negative.")
        self.max_retries = max_retries
        self.queue_failed_calls = queue_failed_calls
        if self.timeout_seconds <= 0:
            raise ValueError("LLM timeout must be greater than zero.")

        if self.provider == "groq":
            key = api_key or settings.groq_api_key or settings.llm_api_key
            if not key:
                self._alert_failure("missing_credentials")
                raise LLMClientError("Set GROQ_API_KEY or LLM_API_KEY to use Groq.")
            self._client = Groq(
                api_key=key,
                timeout=self.timeout_seconds,
                max_retries=0,
            )
        elif self.provider == "gemini":
            try:
                import google.generativeai as genai
                from google.api_core.exceptions import (
                    DeadlineExceeded,
                    GoogleAPICallError,
                    InternalServerError,
                    ResourceExhausted,
                    ServiceUnavailable,
                    TooManyRequests,
                )
            except ImportError as error:
                self._alert_failure("provider_package_missing")
                raise LLMClientError(
                    "Install google-generativeai to use the Gemini provider."
                ) from error
            if not (api_key or settings.gemini_api_key):
                self._alert_failure("missing_credentials")
                raise LLMClientError("Set GEMINI_API_KEY to use Gemini.")
            genai.configure(api_key=api_key or settings.gemini_api_key)
            self._client = genai
            self._gemini_retryable_errors = (
                DeadlineExceeded,
                InternalServerError,
                ResourceExhausted,
                ServiceUnavailable,
                TooManyRequests,
            )
            self._gemini_api_error = GoogleAPICallError
        else:
            self._alert_failure("invalid_provider")
            raise ValueError("LLM_PROVIDER must be 'groq' or 'gemini'.")

        if not self.model:
            self._alert_failure("missing_model")
            raise ValueError("Set LLM_MODEL to a supported model name.")

    def generate(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        started_at = time.perf_counter()
        for attempt in range(self.max_retries + 1):
            try:
                _throttle_request(
                    self.provider,
                    settings.llm_min_request_interval_seconds,
                )
                if self.provider == "groq":
                    text, usage, tool_calls = self._generate_groq(
                        messages, tools, tool_choice, temperature, max_tokens
                    )
                else:
                    text, usage, tool_calls = self._generate_gemini(
                        messages, tools, tool_choice, temperature, max_tokens
                    )
                return LLMResponse(
                    text=text,
                    tokens=usage,
                    latency_ms=round((time.perf_counter() - started_at) * 1000),
                    tool_calls=tool_calls,
                    model=self.model,
                    provider=self.provider,
                )
            except _RetryableProviderError as error:
                provider_error_type = _root_provider_error_type(error)
                if attempt == self.max_retries:
                    LOGGER.error(
                        "%s retries exhausted; underlying provider error type: %s.",
                        self.provider,
                        provider_error_type,
                        extra={
                            "provider": self.provider,
                            "provider_error_type": provider_error_type,
                            "attempts": attempt + 1,
                        },
                    )
                    if (
                        self.provider == "groq"
                        and settings.llm_fallback_provider == "gemini"
                    ):
                        return self._generate_gemini_fallback(
                            messages=messages,
                            tools=tools,
                            tool_choice=tool_choice,
                            temperature=temperature,
                            max_tokens=max_tokens,
                            groq_error=error,
                            started_at=started_at,
                        )
                    self._record_failed_request(
                        messages=messages,
                        tools=tools,
                        tool_choice=tool_choice,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        error_type="retry_exhausted",
                    )
                    raise LLMClientError(
                        f"{self.provider} request failed after {attempt + 1} attempts."
                    ) from error
                delay = min(
                    INITIAL_BACKOFF_SECONDS * (2**attempt),
                    MAX_BACKOFF_SECONDS,
                )
                LOGGER.warning(
                    "%s request failed transiently with provider error type %s; "
                    "retry %d/%d in %.1f seconds",
                    self.provider,
                    provider_error_type,
                    attempt + 1,
                    self.max_retries,
                    delay,
                    extra={
                        "provider": self.provider,
                        "provider_error_type": provider_error_type,
                        "attempt": attempt + 1,
                    },
                )
                time.sleep(delay)
            except LLMClientError:
                self._record_failed_request(
                    messages=messages,
                    tools=tools,
                    tool_choice=tool_choice,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    error_type="provider_rejected_request",
                )
                raise

        raise LLMClientError(f"{self.provider} request failed.")

    def _generate_gemini_fallback(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        tool_choice: str | dict[str, Any] | None,
        temperature: float | None,
        max_tokens: int | None,
        groq_error: _RetryableProviderError,
        started_at: float,
    ) -> LLMResponse:
        groq_error_type = _root_provider_error_type(groq_error)
        LOGGER.warning(
            "Groq retries exhausted after provider error type %s; "
            "retrying the request with Gemini.",
            groq_error_type,
            extra={
                "model": DEFAULT_MODELS["gemini"],
                "provider_error_type": groq_error_type,
            },
        )
        try:
            fallback_client = LLMClient(
                provider="gemini",
                model=DEFAULT_MODELS["gemini"],
                queue_failed_calls=False,
                max_retries=self.max_retries,
            )
            response = fallback_client.generate(
                messages,
                tools=tools,
                tool_choice=tool_choice,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return replace(
                response,
                latency_ms=round((time.perf_counter() - started_at) * 1000),
            )
        except (LLMClientError, ValueError) as fallback_error:
            fallback_error_type = _root_provider_error_type(fallback_error)
            LOGGER.warning(
                "Gemini fallback failed after Groq retries; underlying provider "
                "error type: %s.",
                fallback_error_type,
                extra={
                    "error_type": type(fallback_error).__name__,
                    "provider_error_type": fallback_error_type,
                },
            )
            self._record_failed_request(
                messages=messages,
                tools=tools,
                tool_choice=tool_choice,
                temperature=temperature,
                max_tokens=max_tokens,
                error_type="fallback_exhausted",
            )
            raise LLMClientError(
                "Groq retries were exhausted and the Gemini fallback failed."
            ) from groq_error

    def _record_failed_request(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        tool_choice: str | dict[str, Any] | None,
        temperature: float | None,
        max_tokens: int | None,
        error_type: str,
    ) -> None:
        if not self.queue_failed_calls:
            return
        from backend.outbox import queue_failed_llm_call

        item_id = queue_failed_llm_call(
            provider=self.provider,
            model=self.model,
            messages=messages,
            tools=tools,
            tool_choice=tool_choice,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        self._alert_failure(
            error_type if item_id else "retry_queue_unavailable",
            idempotency_suffix=item_id,
        )

    def _alert_failure(
        self,
        error_type: str,
        *,
        idempotency_suffix: str | None = None,
    ) -> None:
        if not self.queue_failed_calls:
            return
        from backend.outbox import send_alert

        send_alert(
            "llm_failure",
            {
                "component": self.provider,
                "error_type": error_type,
                "model": self.model,
            },
            idempotency_key=f"llm-failure:{idempotency_suffix or uuid.uuid4()}",
        )

    def _generate_groq(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        tool_choice: str | dict[str, Any] | None,
        temperature: float | None,
        max_tokens: int | None,
    ) -> tuple[str, TokenUsage, list[ToolCall]]:
        parameters: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
        }
        if tools:
            parameters["tools"] = tools
        if tool_choice is not None:
            parameters["tool_choice"] = tool_choice
        if temperature is not None:
            parameters["temperature"] = temperature
        if max_tokens is not None:
            parameters["max_tokens"] = max_tokens

        try:
            response = self._client.chat.completions.create(**parameters)
        except APIConnectionError as error:
            raise _RetryableProviderError("Groq connection failed.") from error
        except APIStatusError as error:
            if error.status_code == 429 or error.status_code >= 500:
                raise _RetryableProviderError(
                    f"Groq returned HTTP {error.status_code}."
                ) from error
            raise LLMClientError(
                f"Groq rejected the request with HTTP {error.status_code}."
            ) from error

        if not response.choices:
            raise LLMClientError("Groq returned no response choices.")
        message = response.choices[0].message
        content = message.content
        text = content if isinstance(content, str) else self._text_from_parts(content)
        usage = response.usage
        tokens = TokenUsage(
            prompt_tokens=getattr(usage, "prompt_tokens", None),
            completion_tokens=getattr(usage, "completion_tokens", None),
            total_tokens=getattr(usage, "total_tokens", None),
        )
        calls = [
            ToolCall(
                id=call.id,
                name=call.function.name,
                arguments=self._parse_tool_arguments(call.function.arguments),
            )
            for call in (message.tool_calls or [])
        ]
        return text or "", tokens, calls

    def _generate_gemini(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        tool_choice: str | dict[str, Any] | None,
        temperature: float | None,
        max_tokens: int | None,
    ) -> tuple[str, TokenUsage, list[ToolCall]]:
        system_instruction, contents = self._gemini_contents(messages)
        parameters: dict[str, Any] = {}
        if system_instruction:
            parameters["system_instruction"] = system_instruction
        if tools:
            parameters["tools"] = self._gemini_tools(tools)
            tool_config = self._gemini_tool_config(tool_choice)
            if tool_config is not None:
                parameters["tool_config"] = tool_config
        model = self._client.GenerativeModel(self.model, **parameters)

        generation_config: dict[str, Any] = {}
        if temperature is not None:
            generation_config["temperature"] = temperature
        if max_tokens is not None:
            generation_config["max_output_tokens"] = max_tokens
        try:
            response = model.generate_content(
                contents,
                generation_config=generation_config or None,
                request_options={"timeout": self.timeout_seconds},
            )
        except self._gemini_retryable_errors as error:
            raise _RetryableProviderError("Gemini request failed transiently.") from error
        except self._gemini_api_error as error:
            raise LLMClientError("Gemini rejected the request.") from error
        except (
            TimeoutError,
            ConnectionError,
            RequestsConnectionError,
            RequestsTimeout,
        ) as error:
            raise _RetryableProviderError("Gemini connection failed.") from error

        text_parts: list[str] = []
        calls: list[ToolCall] = []
        for candidate in response.candidates or []:
            for part in candidate.content.parts:
                if part.text:
                    text_parts.append(part.text)
                function_call = part.function_call
                if function_call.name:
                    from google.protobuf.json_format import MessageToDict

                    calls.append(
                        ToolCall(
                            name=function_call.name,
                            arguments=MessageToDict(
                                function_call.args,
                                preserving_proto_field_name=True,
                            ),
                        )
                    )

        usage = response.usage_metadata
        tokens = TokenUsage(
            prompt_tokens=getattr(usage, "prompt_token_count", None),
            completion_tokens=getattr(usage, "candidates_token_count", None),
            total_tokens=getattr(usage, "total_token_count", None),
        )
        return "\n".join(text_parts), tokens, calls

    @staticmethod
    def _text_from_parts(parts: Any) -> str:
        if not isinstance(parts, list):
            return ""
        return "".join(
            getattr(part, "text", "")
            for part in parts
            if getattr(part, "type", None) == "text"
        )

    @staticmethod
    def _parse_tool_arguments(
        arguments: str | dict[str, Any] | None,
    ) -> dict[str, Any]:
        if isinstance(arguments, dict):
            return arguments
        try:
            parsed = json.loads(arguments or "{}")
        except json.JSONDecodeError as error:
            raise LLMClientError("Provider returned invalid JSON tool arguments.") from error
        if not isinstance(parsed, dict):
            raise LLMClientError("Provider tool arguments must be a JSON object.")
        return parsed

    def _gemini_contents(
        self,
        messages: list[dict[str, Any]],
    ) -> tuple[str, list[dict[str, Any]]]:
        system_messages: list[str] = []
        contents: list[dict[str, Any]] = []
        for message in messages:
            role = message.get("role")
            text = message.get("content") or ""
            if role == "system":
                system_messages.append(str(text))
            elif role in {"user", "assistant"}:
                parts: list[Any] = [str(text)] if text else []
                for call in message.get("tool_calls") or []:
                    function = call.get("function", {})
                    arguments = self._parse_tool_arguments(function.get("arguments"))
                    parts.append(
                        {
                            "function_call": {
                                "name": function.get("name", ""),
                                "args": arguments,
                            }
                        }
                    )
                contents.append(
                    {"role": "model" if role == "assistant" else "user", "parts": parts}
                )
            elif role == "tool":
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "function_response": {
                                    "name": message.get("name", "tool"),
                                    "response": {
                                        "content": (
                                            json.dumps(text, ensure_ascii=False)
                                            if isinstance(text, (dict, list))
                                            else str(text)
                                        )
                                    },
                                }
                            }
                        ],
                    }
                )
            else:
                raise ValueError(f"Unsupported message role: {role!r}")
        return "\n".join(system_messages), contents

    def _gemini_tools(self, tools: list[dict[str, Any]]) -> list[Any]:
        declarations = []
        for tool in tools:
            function = tool.get("function", tool)
            declarations.append(
                self._client.protos.FunctionDeclaration(
                    name=function["name"],
                    description=function.get("description", ""),
                    parameters=self._gemini_schema(
                        function.get("parameters", {"type": "object", "properties": {}})
                    ),
                )
            )
        return [self._client.protos.Tool(function_declarations=declarations)]

    def _gemini_schema(self, schema: dict[str, Any]) -> Any:
        type_names = {
            "array": "ARRAY",
            "boolean": "BOOLEAN",
            "integer": "INTEGER",
            "number": "NUMBER",
            "object": "OBJECT",
            "string": "STRING",
        }
        fields: dict[str, Any] = {
            "type": type_names.get(schema.get("type", "object"), "OBJECT")
        }
        if "description" in schema:
            fields["description"] = schema["description"]
        if schema.get("properties"):
            fields["properties"] = {
                key: self._gemini_schema(value)
                for key, value in schema["properties"].items()
            }
        if "required" in schema:
            fields["required"] = schema["required"]
        if "items" in schema:
            fields["items"] = self._gemini_schema(schema["items"])
        if "enum" in schema:
            fields["enum"] = schema["enum"]
        return self._client.protos.Schema(**fields)

    def _gemini_tool_config(
        self,
        tool_choice: str | dict[str, Any] | None,
    ) -> Any | None:
        if tool_choice is None or tool_choice == "auto":
            return None
        choice = tool_choice
        allowed_names = None
        if isinstance(tool_choice, dict):
            function = tool_choice.get("function", {})
            allowed_names = [function["name"]] if function.get("name") else None
            choice = "required"
        modes = {"none": "NONE", "required": "ANY"}
        mode = modes.get(str(choice).lower())
        if mode is None:
            raise ValueError("Gemini tool_choice must be auto, none, or required.")
        config: dict[str, Any] = {"mode": mode}
        if allowed_names:
            config["allowed_function_names"] = allowed_names
        return self._client.protos.ToolConfig(
            function_calling_config=self._client.protos.FunctionCallingConfig(**config)
        )
