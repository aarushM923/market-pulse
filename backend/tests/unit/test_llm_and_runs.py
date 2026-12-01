"""LLM provider wiring (with fake SDK clients, no network) and the database-level runs."""

import datetime as dt
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.alerts.curve import run_alerts
from marketpulse.alerts.notify import ConsoleNotifier
from marketpulse.analysis import llm
from marketpulse.analysis.taylor import run_taylor
from marketpulse.config import Settings
from marketpulse.models import CurveAlert, Observation, Series, TaylorMonthly

D = dt.date
REPLY = '{"score": 0.1, "confidence": 0.5, "rate_decision": "hold", "reason": "x"}'


class FakeOpenAICompletions:
    def __init__(self) -> None:
        self.kwargs: dict[str, Any] = {}

    def create(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=REPLY))],
            usage=SimpleNamespace(prompt_tokens=900, completion_tokens=40),
            model_dump=lambda mode: {"ok": True},
        )


class FakeAnthropicMessages:
    def __init__(self, stop_reason: str = "end_turn") -> None:
        self.kwargs: dict[str, Any] = {}
        self.stop_reason = stop_reason

    def create(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=REPLY)],
            usage=SimpleNamespace(input_tokens=800, output_tokens=60),
            model_dump=lambda mode: {"ok": True},
        )


def test_openai_request_shape() -> None:
    client = llm.OpenAILLM("sk-test")
    fake = FakeOpenAICompletions()
    client._client = SimpleNamespace(chat=SimpleNamespace(completions=fake))  # type: ignore[assignment]
    resp = client.complete_json("SYS", "USER", {"type": "object"})
    assert resp.text == REPLY and resp.input_tokens == 900
    assert fake.kwargs["temperature"] == 0
    assert fake.kwargs["model"] == "gpt-4o-mini"
    assert fake.kwargs["response_format"]["json_schema"]["strict"] is True
    assert fake.kwargs["messages"][0] == {"role": "system", "content": "SYS"}


def test_anthropic_request_shape_and_refusal() -> None:
    client = llm.AnthropicLLM("sk-ant-test")
    fake = FakeAnthropicMessages()
    client._client = SimpleNamespace(messages=fake)  # type: ignore[assignment]
    resp = client.complete_json("SYS", "USER", {"type": "object"})
    assert resp.text == REPLY and resp.output_tokens == 60  # skips the thinking block
    assert fake.kwargs["model"] == "claude-haiku-5-5"
    assert fake.kwargs["output_config"]["format"]["type"] == "json_schema"
    assert "temperature" not in fake.kwargs  # current Claude models reject it
    client._client = SimpleNamespace(messages=FakeAnthropicMessages("refusal"))  # type: ignore[assignment]
    with pytest.raises(llm.LLMError, match="refusal"):
        client.complete_json("SYS", "USER", {})


def test_make_llm_picks_provider_from_keys() -> None:
    assert isinstance(
        llm.make_llm(Settings(llm_provider="auto", openai_api_key="sk", anthropic_api_key=None)),
        llm.OpenAILLM,
    )
    picked = llm.make_llm(
        Settings(
            llm_provider="auto", openai_api_key=None, anthropic_api_key="ak", llm_model="claude-x"
        )
    )
    assert isinstance(picked, llm.AnthropicLLM) and picked.model == "claude-x"
    assert isinstance(llm.make_llm(Settings(llm_provider="fake")), llm.FakeLLM)
    with pytest.raises(llm.LLMError, match="No LLM key"):
        llm.make_llm(Settings(llm_provider="auto", openai_api_key=None, anthropic_api_key=None))


def test_fake_llm_runs_out() -> None:
    with pytest.raises(llm.LLMError):
        llm.FakeLLM([]).complete_json("s", "u", {})


def add_series(session: Session, sid: str, points: dict[dt.date, float | None]) -> None:
    session.add(Series(id=sid, title=sid, units="u", frequency="M"))
    session.add_all(Observation(series_id=sid, date=d, value=v) for d, v in points.items())


def test_run_taylor_rebuilds_table(session: Session) -> None:
    add_series(session, "PCEPILFE", {D(2021, 1, 1): 100.0, D(2022, 1, 1): 105.0})
    add_series(session, "UNRATE", {D(2022, 1, 1): 4.0})
    add_series(session, "NROU", {D(2022, 1, 1): 4.5})
    add_series(session, "DFF", {D(2022, 1, 3): 0.08, D(2022, 1, 4): None})
    session.commit()
    run_taylor(session)
    run_taylor(session)  # rerun replaces rather than duplicates
    rows = session.scalars(select(TaylorMonthly)).all()
    assert len(rows) == 1
    # pi = 5, u = 4, u* = 4.5 -> 2 + 5 + 1.5 + 0.5 = 9.0; actual 0.08 -> gap -8.92
    assert rows[0].taylor_rate == pytest.approx(9.0)
    assert rows[0].gap == pytest.approx(-8.92)


def test_run_alerts_backfill_then_new_alert(session: Session) -> None:
    add_series(session, "T10Y2Y", {D(2022, 7, 1): 0.06, D(2022, 7, 5): -0.05})
    add_series(session, "DGS2", {D(2022, 11, 2): 4.5})
    add_series(session, "DGS10", {D(2022, 11, 2): 4.1})
    session.commit()
    notifier = ConsoleNotifier()
    assert run_alerts(session, notifier, "u") == {"total_alerts": 1, "new": 0, "emailed": 0}

    session.add(Observation(series_id="T10Y2Y", date=D(2022, 11, 2), value=-0.40))
    session.commit()
    assert run_alerts(session, notifier, "u") == {"total_alerts": 2, "new": 1, "emailed": 1}
    subject, body = notifier.sent[0]
    assert subject == "Market Pulse: 2s10s moved -35.0 bps on 2022-11-02"
    assert "2-year yield: 4.50%" in body
    alert = session.get(CurveAlert, D(2022, 11, 2))
    assert alert is not None and alert.channel == "console" and alert.notified_at is not None
