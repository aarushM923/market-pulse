"""One LLM interface with three implementations: OpenAI, Anthropic and a fake for tests.

The rest of the code only calls `llm.complete_json(...)`, so switching provider is a
one-line change in .env (LLM_PROVIDER) and tests never touch the network.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from marketpulse.config import Settings

# US dollars per 1 million tokens: (input, output). Used only for the dry-run estimate.
PRICES_PER_MILLION: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "claude-haiku-5-5": (0.10, 0.50),
}
DEFAULT_MODELS = {"openai": "gpt-4o-mini", "anthropic": "claude-haiku-5-5"}


class LLMError(RuntimeError):
    pass


@dataclass(frozen=True)
class LLMResponse:
    text: str  # the JSON string the model returned
    model: str
    input_tokens: int
    output_tokens: int
    raw: dict[str, Any] = field(default_factory=dict)


class LLM(Protocol):
    model: str

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> LLMResponse: ...


class OpenAILLM:
    """OpenAI chat completions with a strict JSON schema and temperature 0."""

    def __init__(self, api_key: str, model: str = DEFAULT_MODELS["openai"]) -> None:
        import openai  # imported here so tests never need it

        self.model = model
        self._client = openai.OpenAI(api_key=api_key, max_retries=3)

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> LLMResponse:
        resp = self._client.chat.completions.create(
            model=self.model,
            temperature=0,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "result", "schema": schema, "strict": True},
            },
        )
        usage = resp.usage
        return LLMResponse(
            text=resp.choices[0].message.content or "",
            model=self.model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            raw=resp.model_dump(mode="json"),
        )


class AnthropicLLM:
    """Anthropic Messages API with structured JSON output.

    Current Claude models reject sampling parameters such as temperature, so instead of
    temperature 0 we use a JSON schema plus low reasoning effort to keep answers steady.
    The stability check (tone.stability_check) measures how steady they actually are.
    """

    def __init__(self, api_key: str, model: str = DEFAULT_MODELS["anthropic"]) -> None:
        import anthropic

        self.model = model
        self._client = anthropic.Anthropic(api_key=api_key, max_retries=3)

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> LLMResponse:
        resp = self._client.messages.create(
            model=self.model,
            max_tokens=4000,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
        )
        if resp.stop_reason == "refusal":
            raise LLMError("model declined to answer (stop_reason=refusal)")
        text = next((b.text for b in resp.content if b.type == "text"), "")
        return LLMResponse(
            text=text,
            model=self.model,
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
            raw=resp.model_dump(mode="json"),
        )


class FakeLLM:
    """Test double. Give it a list of canned replies, or a function of the user message.

    Each reply is a dict (sent as JSON) or a raw string (to test invalid JSON).
    """

    def __init__(
        self,
        replies: list[dict[str, Any] | str] | None = None,
        responder: Callable[[str], dict[str, Any] | str] | None = None,
        model: str = "fake-model",
    ) -> None:
        self.model = model
        self._replies = list(replies or [])
        self._responder = responder
        self.calls: list[tuple[str, str]] = []

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> LLMResponse:
        self.calls.append((system, user))
        if self._responder is not None:
            reply = self._responder(user)
        elif self._replies:
            reply = self._replies.pop(0)
        else:
            raise LLMError("FakeLLM ran out of replies")
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return LLMResponse(
            text=text, model=self.model, input_tokens=len(user) // 4, output_tokens=40
        )


def make_llm(settings: Settings) -> LLM:
    """Pick a provider from LLM_PROVIDER, or in 'auto' mode from whichever key is set."""
    provider = settings.llm_provider.lower()
    openai_key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else ""
    anthropic_key = (
        settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else ""
    )
    if provider == "auto":
        provider = "openai" if openai_key else "anthropic" if anthropic_key else ""
    if provider == "fake":
        return FakeLLM(
            responder=lambda _: {
                "score": 0.0,
                "confidence": 0.5,
                "rate_decision": "hold",
                "reason": "Fake.",
            }
        )
    if provider == "openai" and openai_key:
        return OpenAILLM(openai_key, settings.llm_model or DEFAULT_MODELS["openai"])
    if provider == "anthropic" and anthropic_key:
        return AnthropicLLM(anthropic_key, settings.llm_model or DEFAULT_MODELS["anthropic"])
    raise LLMError("No LLM key found. Put OPENAI_API_KEY or ANTHROPIC_API_KEY in .env (gate H1).")


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """Dollar cost for a number of tokens. Unknown models use the pricier known rate."""
    price_in, price_out = PRICES_PER_MILLION.get(model, max(PRICES_PER_MILLION.values()))
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000
