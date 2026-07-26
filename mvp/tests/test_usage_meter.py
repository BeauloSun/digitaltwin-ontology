from __future__ import annotations

import asyncio
import inspect
import json
import pkgutil
from pathlib import Path

import httpx
import pytest

import manju_backend.adapters as adapters_package
from manju_backend.adapters import (
    JsonlUsageMeter,
    OpenAICompatibleEmbeddingProvider,
    OpenAICompatibleSummaryProvider,
    OpenAIEmbeddingSettings,
    OpenAISummarySettings,
    usage_meter_from_environment,
)
from manju_backend.ports import (
    EmbeddingProviderUnavailable,
    EmbeddingRequest,
    SummaryLengthUnit,
    SummaryProviderUnavailable,
    SummaryRequest,
    UsageEvent,
    UsageMeter,
    UsageOutcome,
)


class _RecordingMeter(UsageMeter):
    def __init__(self) -> None:
        self.events: list[UsageEvent] = []

    def record(self, event: UsageEvent) -> None:
        self.events.append(event)


class _FailingMeter(UsageMeter):
    def record(self, event: UsageEvent) -> None:
        raise RuntimeError("ledger is unavailable")


def _summary_settings(**overrides: object) -> OpenAISummarySettings:
    values: dict[str, object] = {
        "endpoint": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        "model": "qwen-plus",
        "timeout_seconds": 1.0,
        "max_attempts": 2,
        "retry_base_seconds": 0.01,
        "retry_max_seconds": 0.02,
    }
    values.update(overrides)
    return OpenAISummarySettings(**values)  # type: ignore[arg-type]


def _summary_request() -> SummaryRequest:
    return SummaryRequest(
        source_text="A cooling-loop pump in kiln line 2.",
        target_length=100,
        length_unit=SummaryLengthUnit.CHARACTERS,
    )


def _summary_response(**usage: object) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": json.dumps({"summary": "A cooling-loop pump."}),
                        "refusal": None,
                    },
                }
            ],
            "usage": usage,
        },
    )


def test_every_model_calling_adapter_can_be_metered() -> None:
    """No provider adapter may ship without a way to record what it costs.

    The AI usage dashboard claims to show *every* model call. That claim is a
    coverage guarantee, so it is enforced here rather than remembered: a new
    outbound adapter that talks to a model provider fails this test until it
    accepts a ``usage_meter``.
    """

    unmetered: list[str] = []
    for module in pkgutil.iter_modules(adapters_package.__path__):
        # Provider transports are the OpenAI-compatible HTTP adapters; the
        # meter adapter itself and pure helpers have nothing to record.
        if not module.name.startswith("openai_"):
            continue
        imported = __import__(
            f"manju_backend.adapters.{module.name}",
            fromlist=["*"],
        )
        for name, value in vars(imported).items():
            if not inspect.isclass(value) or not name.startswith("OpenAICompatible"):
                continue
            if "usage_meter" not in inspect.signature(value.__init__).parameters:
                unmetered.append(f"{module.name}.{name}")

    assert not unmetered, f"provider adapters without a usage meter: {unmetered}"


def test_composition_defaults_attach_the_ledger_when_configured(tmp_path: Path) -> None:
    """Every composition root meters by default, so no process opts out silently."""

    from manju_backend.embedding_configuration import metered_embedding_provider
    from manju_backend.summary_configuration import metered_summary_provider

    ledger = tmp_path / "ai-usage.jsonl"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MANJU_USAGE_LEDGER_PATH", str(ledger))
        summary = metered_summary_provider(_summary_settings())
        embedding = metered_embedding_provider(
            OpenAIEmbeddingSettings(
                endpoint="http://127.0.0.1:11434/v1/embeddings",
                model="qwen3-embedding:0.6b",
                dimensions=3,
            )
        )

    assert summary._usage_meter is not None
    assert embedding._usage_meter is not None

    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("MANJU_USAGE_LEDGER_PATH", raising=False)
        assert metered_summary_provider(_summary_settings())._usage_meter is None


def test_usage_event_rejects_impossible_cost_bases() -> None:
    with pytest.raises(ValueError):
        UsageEvent(
            use_case=" ",
            provider="dashscope",
            model="qwen-plus",
            outcome=UsageOutcome.OK,
            latency_ms=1.0,
        )
    with pytest.raises(ValueError):
        UsageEvent(
            use_case="ask",
            provider="dashscope",
            model="qwen-plus",
            outcome=UsageOutcome.OK,
            latency_ms=-1.0,
        )
    with pytest.raises(ValueError):
        # Cached input is a subset of input; the dashboard prices the remainder.
        UsageEvent(
            use_case="ask",
            provider="dashscope",
            model="qwen-plus",
            outcome=UsageOutcome.OK,
            latency_ms=1.0,
            input_tokens=10,
            cached_input_tokens=11,
        )


def test_summary_adapter_meters_billed_tokens_and_latency() -> None:
    meter = _RecordingMeter()
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _request: _summary_response(
                prompt_tokens=1_200,
                completion_tokens=180,
                prompt_tokens_details={"cached_tokens": 512},
            )
        )
    )
    provider = OpenAICompatibleSummaryProvider(
        _summary_settings(),
        client=client,
        usage_meter=meter,
    )

    asyncio.run(provider.summarize(_summary_request()))

    assert len(meter.events) == 1
    event = meter.events[0]
    assert event.use_case == "semantic_card_summary"
    assert event.provider == "dashscope"
    assert event.model == "qwen-plus"
    assert event.outcome is UsageOutcome.OK
    assert (event.input_tokens, event.cached_input_tokens, event.output_tokens) == (
        1_200,
        512,
        180,
    )
    assert event.latency_ms >= 0.0


def test_summary_adapter_meters_every_attempt_including_failures() -> None:
    meter = _RecordingMeter()
    responses = iter([httpx.Response(429), _summary_response(prompt_tokens=10)])
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _request: next(responses)))
    provider = OpenAICompatibleSummaryProvider(
        _summary_settings(),
        client=client,
        usage_meter=meter,
        sleeper=_no_sleep,
    )

    asyncio.run(provider.summarize(_summary_request()))

    # A rate-limited attempt still consumed a request slot, so it is its own row.
    assert [event.outcome for event in meter.events] == [UsageOutcome.ERROR, UsageOutcome.OK]
    assert meter.events[0].detail == "http_429"


def test_summary_adapter_survives_a_broken_meter() -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _request: _summary_response()))
    provider = OpenAICompatibleSummaryProvider(
        _summary_settings(),
        client=client,
        usage_meter=_FailingMeter(),
    )

    result = asyncio.run(provider.summarize(_summary_request()))

    assert result.summary == "A cooling-loop pump."


def test_embedding_adapter_meters_batch_size_and_local_provider() -> None:
    meter = _RecordingMeter()
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(
                200,
                json={
                    "data": [
                        {"index": 0, "embedding": [0.1, 0.2, 0.3]},
                        {"index": 1, "embedding": [0.4, 0.5, 0.6]},
                    ],
                    "usage": {"total_tokens": 24},
                },
            )
        )
    )
    provider = OpenAICompatibleEmbeddingProvider(
        OpenAIEmbeddingSettings(
            endpoint="http://127.0.0.1:11434/v1/embeddings",
            model="qwen3-embedding:0.6b",
            dimensions=3,
        ),
        client=client,
        usage_meter=meter,
    )

    asyncio.run(provider.embed(EmbeddingRequest(("kiln", "pump"))))

    assert len(meter.events) == 1
    event = meter.events[0]
    assert event.use_case == "resource_embedding"
    # Loopback endpoints are self-hosted; the dashboard must price them at zero.
    assert event.provider == "local"
    assert event.items == 2
    assert event.input_tokens == 24


def test_embedding_adapter_meters_a_failed_call() -> None:
    meter = _RecordingMeter()
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _request: httpx.Response(500)))
    provider = OpenAICompatibleEmbeddingProvider(
        OpenAIEmbeddingSettings(
            endpoint="http://127.0.0.1:11434/v1/embeddings",
            model="qwen3-embedding:0.6b",
            dimensions=3,
        ),
        client=client,
        usage_meter=meter,
    )

    with pytest.raises(EmbeddingProviderUnavailable):
        asyncio.run(provider.embed(EmbeddingRequest(("kiln",))))

    assert [event.outcome for event in meter.events] == [UsageOutcome.ERROR]


def test_jsonl_meter_appends_one_line_per_event(tmp_path: Path) -> None:
    ledger = tmp_path / "nested" / "ai-usage.jsonl"
    meter = JsonlUsageMeter(ledger)

    for index in range(2):
        meter.record(
            UsageEvent(
                use_case="ask",
                provider="dashscope",
                model="qwen3.6-plus",
                outcome=UsageOutcome.OK,
                latency_ms=1_500.0 + index,
                input_tokens=100,
                output_tokens=20,
            )
        )

    lines = ledger.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    record = json.loads(lines[0])
    assert record["use_case"] == "ask"
    assert record["requests"] == 1
    assert record["output_tokens"] == 20
    assert record["ts"].endswith("+00:00")


def test_jsonl_meter_never_raises_on_an_unwritable_ledger(tmp_path: Path) -> None:
    blocked = tmp_path / "file"
    blocked.write_text("not a directory", encoding="utf-8")
    meter = JsonlUsageMeter(blocked / "ai-usage.jsonl")

    meter.record(
        UsageEvent(
            use_case="ask",
            provider="dashscope",
            model="qwen3.6-plus",
            outcome=UsageOutcome.OK,
            latency_ms=1.0,
        )
    )


def test_usage_meter_is_absent_until_a_path_is_configured(tmp_path: Path) -> None:
    assert usage_meter_from_environment({}) is None
    assert usage_meter_from_environment({"MANJU_USAGE_LEDGER_PATH": "   "}) is None
    # A relative path would resolve differently per worker process.
    assert usage_meter_from_environment({"MANJU_USAGE_LEDGER_PATH": "ai-usage.jsonl"}) is None

    configured = usage_meter_from_environment(
        {"MANJU_USAGE_LEDGER_PATH": str(tmp_path / "ai-usage.jsonl")}
    )
    assert configured is not None
    assert configured.path == tmp_path / "ai-usage.jsonl"


async def _no_sleep(_seconds: float) -> None:
    return None


def test_summary_adapter_meters_a_transport_failure() -> None:
    meter = _RecordingMeter()

    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleSummaryProvider(
        _summary_settings(max_attempts=1),
        client=client,
        usage_meter=meter,
        sleeper=_no_sleep,
    )

    with pytest.raises(SummaryProviderUnavailable):
        asyncio.run(provider.summarize(_summary_request()))

    assert [event.detail for event in meter.events] == ["connection_error"]
