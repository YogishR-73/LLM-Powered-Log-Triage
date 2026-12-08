"""Offline tests for the B2 semantic-only LLM adapter.

No network access, API credentials or external datasets are used. Retrieval is
exercised through the real Member 3 ``HybridEventRetriever`` with a deterministic
local stand-in encoder, and through fake retrievers for failure isolation.
"""

from __future__ import annotations

import json

import numpy as np
import pytest
from pydantic import ValidationError

from evaluation.b2_semantic_only_llm import (
    B2_PROMPT_VERSION,
    EVIDENCE_CONTEXT_MARKER,
    SemanticOnlyLLMBaseline,
    SemanticRetrievalError,
    build_semantic_query,
    select_semantic_evidence,
)
from evaluation.metrics import efficiency_summary
from evaluation.pipeline_adapter import evaluate_fixture_with_adapter
from evaluation.schemas import IncidentCase, IncidentInput, RCADatasetFixture
from src.evidence.schemas import EventSnapshot
from src.llm.client import LLMCompletion, LLMUsage
from src.retrieval.event_retriever import RetrievalHit

_FORBIDDEN_PROMPT_KEYS = (
    "root_cause",
    "root_cause_service",
    "root_cause_event_id",
    "fault_type",
    "description",
    "ground_truth",
    "label",
    "labels",
)

# Member 1's project log format, which yields service and severity fields.
PROJECT_LOG_LINES = [
    "2026-01-01 00:00:00 [INFO] api: accepted request",
    "2026-01-01 00:00:01 [ERROR] api: request timed out after 30s",
    "2026-01-01 00:00:02 [ERROR] database: connection refused",
    "2026-01-01 00:00:03 [WARN] cache: latency elevated",
]


class KeywordEncoder:
    """Deterministic offline stand-in for a local semantic encoder."""

    model_name = "fake-keyword-encoder"

    def encode(self, texts):
        rows = []
        for text in texts:
            lowered = text.casefold()
            error_like = sum(
                lowered.count(token) for token in ("timeout", "timed out", "error")
            )
            rows.append([float(error_like), float(lowered.count("refused")), 1.0])
        return np.asarray(rows, dtype=np.float64)


class FakeLLMClient:
    def __init__(self, output: LLMCompletion | Exception) -> None:
        self.output = output
        self.calls: list[dict] = []

    def complete(self, *, messages, response_format, temperature=0.0):
        self.calls.append(
            {
                "messages": [dict(message) for message in messages],
                "response_format": dict(response_format),
                "temperature": temperature,
            }
        )
        if isinstance(self.output, Exception):
            raise self.output
        return self.output


class RecordingRetriever:
    """Fake retriever that records every search call it receives."""

    def __init__(self, hits=(), *, error: Exception | None = None) -> None:
        self.hits = list(hits)
        self.error = error
        self.calls: list[dict] = []

    def search(
        self,
        query,
        *,
        top_k=10,
        services=None,
        severities=None,
        lexical_weight=1.0,
        semantic_weight=1.0,
    ):
        self.calls.append(
            {
                "query": query,
                "top_k": top_k,
                "services": None if services is None else list(services),
                "severities": None if severities is None else list(severities),
                "lexical_weight": lexical_weight,
                "semantic_weight": semantic_weight,
            }
        )
        if self.error is not None:
            raise self.error
        return list(self.hits)


class RecordingFactory:
    """Fake retriever factory that records the event snapshots it receives."""

    def __init__(self, retriever: RecordingRetriever) -> None:
        self.retriever = retriever
        self.received: list[tuple[EventSnapshot, ...]] = []

    def __call__(self, events):
        self.received.append(tuple(events))
        return self.retriever


class SequencedFactory:
    """Factory returning or raising a prepared outcome per case."""

    def __init__(self, outcomes) -> None:
        self.outcomes = list(outcomes)
        self.received: list[tuple[EventSnapshot, ...]] = []

    def __call__(self, events):
        self.received.append(tuple(events))
        outcome = self.outcomes.pop(0) if self.outcomes else []
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _completion(
    payload: object, *, prompt_tokens: int | None = 11, completion_tokens: int | None = 5
) -> LLMCompletion:
    content = payload if isinstance(payload, str) else json.dumps(payload)
    return LLMCompletion(
        content=content,
        model="fake-b2",
        usage=LLMUsage(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
    )


def _case_input(
    *,
    case_id: str = "case-b2",
    candidate_services: list[str] | None = None,
    log_lines: list[str] | None = None,
) -> IncidentInput:
    return IncidentInput(
        case_id=case_id,
        candidate_services=candidate_services or ["api", "database", "cache"],
        log_lines=log_lines if log_lines is not None else list(PROJECT_LOG_LINES),
        context={"operator_note": "UNIQUE_CONTEXT_MARKER"},
    )


def _snapshot(
    event_id: str,
    *,
    service: str | None,
    message: str,
    severity: str | None = "ERROR",
) -> EventSnapshot:
    return EventSnapshot(
        event_id=event_id,
        timestamp_iso=None,
        severity=severity,
        service=service,
        message=message,
    )


def _hit(event: EventSnapshot, score: float) -> RetrievalHit:
    return RetrievalHit(
        event=event,
        retrieval_score=score,
        lexical_score=None,
        semantic_score=score,
        lexical_rank=None,
        semantic_rank=1,
        retrieval_sources=("semantic",),
    )


def _hit_with_scores(
    event: EventSnapshot, *, retrieval_score: object, semantic_score: object
) -> RetrievalHit:
    """Build a retrieval hit with explicit scores, including invalid values."""
    return RetrievalHit(
        event=event,
        retrieval_score=retrieval_score,
        lexical_score=None,
        semantic_score=semantic_score,
        lexical_rank=None,
        semantic_rank=1,
        retrieval_sources=("semantic",),
    )


def _payload(messages: list[dict[str, str]]) -> dict:
    user = next(message["content"] for message in messages if message["role"] == "user")
    return json.loads(user.split(EVIDENCE_CONTEXT_MARKER, 1)[1])


def _prompt_text(messages: list[dict[str, str]]) -> str:
    return "\n".join(message["content"] for message in messages)


def _fixture(cases: list[IncidentCase]) -> RCADatasetFixture:
    return RCADatasetFixture(
        dataset_name="b2-synthetic",
        dataset_version="0",
        source="unit-test",
        license="test",
        is_synthetic=True,
        cases=cases,
    )


def test_semantic_retrieval_and_prediction_with_local_encoder() -> None:
    client = FakeLLMClient(
        _completion({"ranked_services": ["database", "api"]}, prompt_tokens=20, completion_tokens=7)
    )
    adapter = SemanticOnlyLLMBaseline(client, semantic_encoder=KeywordEncoder())

    prediction = adapter.run_case(_case_input())

    assert prediction.case_id == "case-b2"
    assert prediction.status == "ok"
    assert prediction.ranked_services == ["database", "api"]
    assert prediction.cited_event_ids == []
    assert prediction.token_usage is not None
    assert prediction.token_usage.input_tokens == 20
    assert prediction.token_usage.output_tokens == 7
    assert prediction.token_usage.total_tokens == 27
    assert prediction.token_usage.is_estimated is False
    assert prediction.token_usage.estimated_cost_usd is None
    assert prediction.raw_output is not None
    assert prediction.raw_output["prompt_version"] == B2_PROMPT_VERSION
    assert prediction.raw_output["model"] == "fake-b2"

    retrieval = prediction.raw_output["retrieval"]
    assert retrieval["modality"] == "semantic_only"
    assert retrieval["semantic_weight"] == 1.0
    assert retrieval["lexical_weight"] == 0.0
    assert retrieval["n_indexed_events"] == len(PROJECT_LOG_LINES)
    assert retrieval["n_retrieved_hits"] > 0
    assert retrieval["n_evidence_records"] == retrieval["n_retrieved_hits"]
    assert retrieval["semantic_encoder_name"] == "fake-keyword-encoder"
    assert retrieval["retrieved_event_ids"]

    payload = _payload(client.calls[0]["messages"])
    assert payload["candidate_services"] == ["api", "database", "cache"]
    evidence = payload["retrieved_evidence"]
    assert {record["message"] for record in evidence} == {
        "accepted request",
        "request timed out after 30s",
        "connection refused",
        "latency elevated",
    }
    # Semantic channel only: no lexical scores or lexical provenance.
    assert {tuple(record["retrieval_sources"]) for record in evidence} == {("semantic",)}
    assert all(record["semantic_score"] is not None for record in evidence)
    assert all(isinstance(record["retrieval_score"], float) for record in evidence)

    assert client.calls[0]["temperature"] == 0.0
    assert client.calls[0]["response_format"] == {"type": "json_object"}

    snapshot = adapter.config_snapshot()
    assert snapshot.method_name == "B2_semantic_only_llm"
    assert snapshot.provider == "injected_llm_client"
    assert snapshot.prompt_version == B2_PROMPT_VERSION
    assert snapshot.temperature == 0.0
    assert snapshot.extra_params["retrieval_modality"] == "semantic_only"
    assert snapshot.extra_params["uses_ground_truth"] is False
    assert snapshot.extra_params["fallback_heuristic"] is False
    assert snapshot.extra_params["uses_dependency_expansion"] is False
    assert snapshot.extra_params["uses_temporal_graph"] is False
    assert snapshot.extra_params["uses_verification"] is False


def test_retrieval_receives_only_label_free_incident_input() -> None:
    labelled = IncidentCase(
        case_id="case-b2",
        split="test",
        description="LABEL_SENTINEL_DESCRIPTION",
        fault_type="fault-sentinel-type",
        root_cause_service="api",
        root_cause_event_id="evt-sentinel",
        candidate_services=["api", "database", "cache"],
        log_lines=list(PROJECT_LOG_LINES),
    )
    retriever = RecordingRetriever()
    factory = RecordingFactory(retriever)
    client = FakeLLMClient(_completion({"ranked_services": ["api"]}))
    adapter = SemanticOnlyLLMBaseline(client, retriever_factory=factory)

    prediction = adapter.run_case(labelled.to_input())

    assert prediction.status == "ok"
    assert len(factory.received) == 1
    received_events = factory.received[0]
    assert {event.message for event in received_events} == {
        "accepted request",
        "request timed out after 30s",
        "connection refused",
        "latency elevated",
    }
    assert {event.service for event in received_events} == {"api", "database", "cache"}
    received_dump = json.dumps(
        [event.model_dump(mode="json") for event in received_events], sort_keys=True
    )
    for sentinel in ("LABEL_SENTINEL_DESCRIPTION", "fault-sentinel-type", "evt-sentinel", "test"):
        assert sentinel not in received_dump

    call = retriever.calls[0]
    assert call["services"] is None
    assert call["severities"] is None
    assert call["top_k"] == 16
    assert call["lexical_weight"] == 0.0
    assert call["semantic_weight"] == 1.0
    assert call["query"]
    for sentinel in ("LABEL_SENTINEL_DESCRIPTION", "fault-sentinel-type", "evt-sentinel"):
        assert sentinel not in call["query"]

    prompt_text = _prompt_text(client.calls[0]["messages"])
    for sentinel in ("LABEL_SENTINEL_DESCRIPTION", "fault-sentinel-type", "evt-sentinel"):
        assert sentinel not in prompt_text
    assert "UNIQUE_CONTEXT_MARKER" not in prompt_text

    with pytest.raises(TypeError, match="IncidentInput"):
        adapter.run_case(labelled)  # type: ignore[arg-type]
    assert len(factory.received) == 1
    assert len(client.calls) == 1


def test_prompt_contains_retrieved_evidence_and_candidate_services() -> None:
    hits = [
        _hit(
            _snapshot("evt-api-timeout", service="api", message="request timed out after 30s"),
            0.9,
        ),
        _hit(
            _snapshot("evt-db-refused", service="database", message="connection refused"),
            0.4,
        ),
    ]
    retriever = RecordingRetriever(hits)
    client = FakeLLMClient(_completion({"ranked_services": ["api", "database"]}))
    adapter = SemanticOnlyLLMBaseline(client, retriever_factory=RecordingFactory(retriever))

    adapter.run_case(_case_input())

    payload = _payload(client.calls[0]["messages"])
    assert set(payload) == {"case_id", "candidate_services", "retrieved_evidence"}
    assert payload["case_id"] == "case-b2"
    assert payload["candidate_services"] == ["api", "database", "cache"]

    evidence = payload["retrieved_evidence"]
    assert [record["event_id"] for record in evidence] == ["evt-api-timeout", "evt-db-refused"]
    assert [record["service"] for record in evidence] == ["api", "database"]
    assert [record["retrieval_score"] for record in evidence] == [0.9, 0.4]
    assert all(
        set(record)
        == {
            "event_id",
            "service",
            "severity",
            "timestamp_iso",
            "message",
            "retrieval_score",
            "semantic_score",
            "retrieval_sources",
        }
        for record in evidence
    )
    assert "request timed out after 30s" in payload["retrieved_evidence"][0]["message"]
    prompt_text = _prompt_text(client.calls[0]["messages"])
    assert "evt-api-timeout" in prompt_text
    assert "semantic retrieval relevance is not causal evidence" in prompt_text.lower()


def test_ground_truth_sentinels_never_enter_retrieval_or_prompts() -> None:
    first = IncidentCase(
        case_id="case-first",
        split="smoke",
        description="LABEL_SENTINEL_FIRST",
        fault_type="fault-sentinel-first",
        root_cause_service="api",
        root_cause_event_id="evt-sentinel-first",
        candidate_services=["api", "database"],
        log_lines=[
            "2026-01-01 00:00:01 [ERROR] api: request timed out after 30s",
            "2026-01-01 00:00:02 [INFO] database: accepted connection",
        ],
    )
    second = IncidentCase(
        case_id="case-second",
        split="smoke",
        description="LABEL_SENTINEL_SECOND",
        fault_type="fault-sentinel-second",
        root_cause_service="database",
        root_cause_event_id="evt-sentinel-second",
        candidate_services=["database", "api"],
        log_lines=[
            "2026-01-01 00:00:03 [ERROR] database: connection refused",
            "2026-01-01 00:00:04 [WARN] cache: latency elevated",
        ],
    )
    fixture = _fixture([first, second])

    retriever = RecordingRetriever(
        [
            _hit(
                _snapshot("evt-api-timeout", service="api", message="request timed out after 30s"),
                0.8,
            )
        ]
    )
    factory = RecordingFactory(retriever)
    client = FakeLLMClient(_completion({"ranked_services": ["api", "database"]}))
    result = evaluate_fixture_with_adapter(
        fixture,
        SemanticOnlyLLMBaseline(client, retriever_factory=factory),
        run_id="b2-sentinels",
    )

    assert [item.case_id for item in result.predictions] == ["case-first", "case-second"]
    assert [item.status for item in result.predictions] == ["ok", "ok"]
    assert len(retriever.calls) == len(fixture.cases)

    sentinels = (
        "LABEL_SENTINEL_FIRST",
        "LABEL_SENTINEL_SECOND",
        "fault-sentinel-first",
        "fault-sentinel-second",
        "evt-sentinel-first",
        "evt-sentinel-second",
    )
    for events, call, llm_call, case in zip(
        factory.received, retriever.calls, client.calls, fixture.cases, strict=True
    ):
        observed = "\n".join(
            [
                json.dumps([event.model_dump(mode="json") for event in events], sort_keys=True),
                call["query"],
                _prompt_text(llm_call["messages"]),
            ]
        )
        for sentinel in sentinels:
            assert sentinel not in observed
        ground_truth = case.to_ground_truth()
        assert ground_truth.description not in observed
        assert ground_truth.fault_type not in observed
        assert ground_truth.root_cause_event_id not in observed
        payload = _payload(llm_call["messages"])
        assert set(payload) == {"case_id", "candidate_services", "retrieved_evidence"}
        for key in _FORBIDDEN_PROMPT_KEYS:
            assert key not in observed
        assert payload["candidate_services"] == list(case.candidate_services)

    # Per-case retrieval queries differ; they are derived from each case's logs.
    assert retriever.calls[0]["query"] != retriever.calls[1]["query"]


def test_empty_retrieval_results_still_produce_a_prediction() -> None:
    retriever = RecordingRetriever([])
    client = FakeLLMClient(_completion({"ranked_services": ["api"]}))
    adapter = SemanticOnlyLLMBaseline(client, retriever_factory=RecordingFactory(retriever))

    prediction = adapter.run_case(_case_input())

    assert prediction.status == "ok"
    assert prediction.ranked_services == ["api"]
    payload = _payload(client.calls[0]["messages"])
    assert payload["retrieved_evidence"] == []
    assert prediction.raw_output["retrieval"]["n_retrieved_hits"] == 0
    assert prediction.raw_output["retrieval"]["n_evidence_records"] == 0
    assert prediction.raw_output["retrieval"]["retrieved_event_ids"] == []

    # Real retriever path with an index that ingestion could not populate.
    unparseable = _case_input(
        case_id="case-unparseable", log_lines=["ERROR cache refused connection"]
    )
    real_adapter = SemanticOnlyLLMBaseline(
        FakeLLMClient(_completion({"ranked_services": []})),
        semantic_encoder=KeywordEncoder(),
    )
    empty_prediction = real_adapter.run_case(unparseable)
    assert empty_prediction.status == "ok"
    assert empty_prediction.ranked_services == []
    assert empty_prediction.raw_output["retrieval"]["n_indexed_events"] == 0
    assert empty_prediction.raw_output["retrieval"]["n_retrieved_hits"] == 0


def test_invalid_llm_json_propagates() -> None:
    adapter = SemanticOnlyLLMBaseline(
        FakeLLMClient(_completion("{")),
        retriever_factory=RecordingFactory(RecordingRetriever()),
    )
    with pytest.raises(json.JSONDecodeError):
        adapter.run_case(_case_input())

    for raw in (
        '{"ranked_services": ["api"], "ranked_services": ["database"]}',
        '{"ranked_services": [NaN]}',
        '{"ranked_services": ["api"], "score": Infinity}',
    ):
        duplicate_adapter = SemanticOnlyLLMBaseline(
            FakeLLMClient(_completion(raw)),
            retriever_factory=RecordingFactory(RecordingRetriever()),
        )
        with pytest.raises(json.JSONDecodeError):
            duplicate_adapter.run_case(_case_input())


def test_invalid_ranking_outputs_are_rejected() -> None:
    payloads = (
        {"explanation": "database failed"},
        {"ranked_services": ["payments", "api"]},
        {"ranked_services": ["api", "api"]},
        {"ranked_services": "api"},
        {"ranked_services": ["api", 1]},
        {"ranked_services": ["database", "api"], "explanation": "database failed"},
        {"ranked_services": ["api"], "root_cause_service": "database"},
        {"ranked_services": [" api"]},
    )
    for payload in payloads:
        adapter = SemanticOnlyLLMBaseline(
            FakeLLMClient(_completion(payload)),
            retriever_factory=RecordingFactory(RecordingRetriever()),
        )
        with pytest.raises(ValidationError):
            adapter.run_case(_case_input())


def test_empty_ranking_is_a_successful_prediction() -> None:
    adapter = SemanticOnlyLLMBaseline(
        FakeLLMClient(_completion({"ranked_services": []})),
        retriever_factory=RecordingFactory(RecordingRetriever()),
    )
    prediction = adapter.run_case(_case_input())
    assert prediction.status == "ok"
    assert prediction.ranked_services == []
    assert prediction.case_id == "case-b2"


def test_unknown_token_counts_are_omitted_from_measured_usage() -> None:
    adapter = SemanticOnlyLLMBaseline(
        FakeLLMClient(
            _completion({"ranked_services": ["api"]}, prompt_tokens=None, completion_tokens=None)
        ),
        retriever_factory=RecordingFactory(RecordingRetriever()),
    )
    prediction = adapter.run_case(_case_input())
    assert prediction.token_usage is None
    assert prediction.ranked_services == ["api"]
    summary = efficiency_summary([prediction])
    assert summary["n_predictions_with_token_usage"] == 0
    assert summary["n_measured_token_records"] == 0
    assert summary["n_estimated_token_records"] == 0
    assert summary["input_tokens_total"] is None
    assert summary["estimated_cost_usd_total"] is None


def test_partial_provider_token_report_does_not_invent_the_missing_half() -> None:
    adapter = SemanticOnlyLLMBaseline(
        FakeLLMClient(
            _completion({"ranked_services": ["api"]}, prompt_tokens=4, completion_tokens=None)
        ),
        retriever_factory=RecordingFactory(RecordingRetriever()),
    )
    prediction = adapter.run_case(_case_input())
    assert prediction.token_usage is not None
    assert prediction.token_usage.input_tokens == 4
    assert prediction.token_usage.output_tokens is None
    assert prediction.token_usage.total_tokens is None
    assert prediction.token_usage.is_estimated is False
    assert prediction.token_usage.estimated_cost_usd is None

    zero_adapter = SemanticOnlyLLMBaseline(
        FakeLLMClient(
            _completion({"ranked_services": ["api"]}, prompt_tokens=0, completion_tokens=0)
        ),
        retriever_factory=RecordingFactory(RecordingRetriever()),
    )
    zero_prediction = zero_adapter.run_case(_case_input())
    assert zero_prediction.token_usage is not None
    assert zero_prediction.token_usage.input_tokens == 0
    assert zero_prediction.token_usage.output_tokens == 0
    assert zero_prediction.token_usage.total_tokens == 0
    assert zero_prediction.token_usage.is_estimated is False


# The adapter matches exception class names against the MRO, so these stand-ins
# must carry the real provider names (no leading underscore).
class APITimeoutError(Exception):
    """Stand-in for openai.APITimeoutError, which does not extend TimeoutError."""


class ReadTimeout(Exception):
    """Stand-in for an HTTP read timeout raised by a provider client."""


def test_provider_timeouts_become_timeout_errors_without_leaking_the_original_message() -> None:
    secret = "sk-SECRET-KEY api_key=supersecret"
    for exc in (APITimeoutError(secret), ReadTimeout(secret), TimeoutError(secret)):
        client = FakeLLMClient(exc)
        adapter = SemanticOnlyLLMBaseline(
            client, retriever_factory=RecordingFactory(RecordingRetriever())
        )
        with pytest.raises(TimeoutError, match="LLM provider request timed out") as raised:
            adapter.run_case(_case_input())
        assert secret not in str(raised.value)
        assert client.calls

    fixture = _fixture(
        [
            IncidentCase(
                case_id="timed-out",
                split="smoke",
                description="LABEL_SENTINEL_DESCRIPTION",
                fault_type="cpu",
                root_cause_service="api",
                root_cause_event_id="evt-1",
                candidate_services=["api", "database"],
                log_lines=["2026-01-01 00:00:01 [ERROR] api: request timed out after 30s"],
            ),
            IncidentCase(
                case_id="after-timeout",
                split="smoke",
                description="other",
                fault_type="disk",
                root_cause_service="database",
                root_cause_event_id="evt-2",
                candidate_services=["database", "api"],
                log_lines=["2026-01-01 00:00:02 [ERROR] database: connection refused"],
            ),
        ]
    )

    class TimeoutThenSuccess:
        def __init__(self) -> None:
            self.calls = 0

        def complete(self, *, messages, response_format, temperature=0.0):
            self.calls += 1
            if self.calls == 1:
                raise APITimeoutError(secret)
            return _completion({"ranked_services": ["database"]})

    result = evaluate_fixture_with_adapter(
        fixture,
        SemanticOnlyLLMBaseline(
            TimeoutThenSuccess(), retriever_factory=RecordingFactory(RecordingRetriever())
        ),
        run_id="b2-timeout",
    )
    assert [item.status for item in result.predictions] == ["timeout", "ok"]
    assert result.predictions[0].error_type == "TimeoutError"
    assert result.predictions[0].ranked_services == []
    assert secret not in (result.predictions[0].error_message or "")
    assert result.predictions[1].ranked_services == ["database"]
    assert result.summary.n_failed == 1
    assert result.summary.n_succeeded == 1


def test_retrieval_failures_are_mapped_and_isolated_per_case() -> None:
    secret = "sk-RETRIEVAL-SECRET"
    retriever = RecordingRetriever(error=RuntimeError(f"encoder failed with {secret}"))
    adapter = SemanticOnlyLLMBaseline(
        FakeLLMClient(_completion({"ranked_services": ["api"]})),
        retriever_factory=RecordingFactory(retriever),
    )
    with pytest.raises(SemanticRetrievalError) as raised:
        adapter.run_case(_case_input())
    message = str(raised.value)
    assert secret not in message
    assert "RuntimeError" in message
    assert isinstance(raised.value.__cause__, RuntimeError)

    # A failing semantic encoder on the real retriever path is mapped the same way.
    class BrokenEncoder:
        model_name = "broken-encoder"

        def encode(self, texts):
            raise ValueError(f"model load failed {secret}")

    broken_adapter = SemanticOnlyLLMBaseline(
        FakeLLMClient(_completion({"ranked_services": ["api"]})),
        semantic_encoder=BrokenEncoder(),
    )
    with pytest.raises(SemanticRetrievalError) as broken:
        broken_adapter.run_case(_case_input())
    assert secret not in str(broken.value)
    assert "ValueError" in str(broken.value)

    fixture = _fixture(
        [
            IncidentCase(
                case_id="retrieval-failure",
                split="smoke",
                description="LABEL_SENTINEL_DESCRIPTION",
                fault_type="cpu",
                root_cause_service="api",
                root_cause_event_id="evt-1",
                candidate_services=["api", "database"],
                log_lines=["2026-01-01 00:00:01 [ERROR] api: request timed out after 30s"],
            ),
            IncidentCase(
                case_id="after-failure",
                split="smoke",
                description="other",
                fault_type="disk",
                root_cause_service="database",
                root_cause_event_id="evt-2",
                candidate_services=["database", "api"],
                log_lines=["2026-01-01 00:00:02 [ERROR] database: connection refused"],
            ),
        ]
    )
    factory = SequencedFactory(
        [
            RuntimeError(f"encoder failed with {secret}"),
            RecordingRetriever([]),
        ]
    )
    result = evaluate_fixture_with_adapter(
        fixture,
        SemanticOnlyLLMBaseline(
            FakeLLMClient(_completion({"ranked_services": ["database"]})),
            retriever_factory=factory,
        ),
        run_id="b2-retrieval-failure",
    )
    assert [item.status for item in result.predictions] == ["error", "ok"]
    assert result.predictions[0].error_type == "SemanticRetrievalError"
    assert result.predictions[0].ranked_services == []
    failure_message = result.predictions[0].error_message or ""
    assert secret not in failure_message
    assert "LABEL_SENTINEL_DESCRIPTION" not in failure_message
    assert "evt-1" not in failure_message
    assert result.predictions[1].status == "ok"
    assert len(factory.received) == len(fixture.cases)

    # Systemic failures are never converted into per-case predictions.
    for exc in (MemoryError("oom"), NotImplementedError("not ready")):
        systemic = SemanticOnlyLLMBaseline(
            FakeLLMClient(_completion({"ranked_services": ["api"]})),
            retriever_factory=SequencedFactory([exc]),
        )
        with pytest.raises(type(exc)):
            systemic.run_case(_case_input())


def test_client_and_encoder_secrets_are_not_copied_into_prompts_or_predictions() -> None:
    leaked = "sk-test-secret-value"
    client = FakeLLMClient(_completion({"ranked_services": ["api"]}))
    client.api_key = leaked  # type: ignore[attr-defined]
    client.extra_headers = {"Authorization": f"Bearer {leaked}"}  # type: ignore[attr-defined]

    encoder = KeywordEncoder()
    encoder.api_key = leaked  # type: ignore[attr-defined]

    adapter = SemanticOnlyLLMBaseline(client, semantic_encoder=encoder)
    prediction = adapter.run_case(_case_input())

    combined = _prompt_text(client.calls[0]["messages"])
    snapshot = adapter.config_snapshot()
    assert leaked not in combined
    assert leaked not in str(prediction.raw_output)
    assert leaked not in str(snapshot)
    assert prediction.raw_output["retrieval"]["semantic_encoder_name"] == "fake-keyword-encoder"
    assert prediction.token_usage is not None
    assert prediction.token_usage.estimated_cost_usd is None


def test_deterministic_behaviour_with_fixed_fake_components() -> None:
    def _run() -> tuple[dict, list[str], dict, str]:
        client = FakeLLMClient(_completion({"ranked_services": ["api", "cache"]}))
        adapter = SemanticOnlyLLMBaseline(client, semantic_encoder=KeywordEncoder())
        prediction = adapter.run_case(_case_input())
        return (
            prediction.raw_output,
            prediction.ranked_services,
            prediction.model_dump(mode="json", exclude={"latency_ms"}),
            _prompt_text(client.calls[0]["messages"]),
        )

    first_raw, first_ranked, first_dump, first_prompt = _run()
    second_raw, second_ranked, second_dump, second_prompt = _run()

    assert first_prompt == second_prompt
    assert first_ranked == second_ranked == ["api", "cache"]
    assert first_raw == second_raw
    assert first_dump == second_dump


def test_query_builder_orders_by_severity_deduplicates_and_falls_back() -> None:
    events = (
        _snapshot("evt-1", service="api", message="accepted request", severity="INFO"),
        _snapshot("evt-2", service="api", message="request timed out", severity="ERROR"),
        _snapshot("evt-3", service="cache", message="latency elevated", severity="WARN"),
        _snapshot("evt-4", service="api", message="request timed out", severity="ERROR"),
        _snapshot("evt-5", service="api", message="unlabelled", severity=None),
    )
    query = build_semantic_query(events, [])
    assert query.split("\n")[0] == "request timed out"
    assert query.split("\n")[1] == "latency elevated"
    assert query.count("request timed out") == 1
    assert query.split("\n")[-1] == "unlabelled"

    assert build_semantic_query(events, [], max_messages=2).count("\n") == 1
    assert build_semantic_query((), ["ERROR cache refused connection"]) == (
        "ERROR cache refused connection"
    )
    with pytest.raises(ValueError):
        build_semantic_query(events, [], max_messages=0)


def test_evidence_selection_orders_by_score_and_caps_events() -> None:
    hits = [
        _hit(_snapshot("evt-b", service="api", message="second"), 0.5),
        _hit(_snapshot("evt-c", service="api", message="third"), 0.1),
        _hit(_snapshot("evt-a", service="database", message="first"), 0.9),
    ]
    records, event_ids = select_semantic_evidence(hits, max_events=2)
    assert [record["event_id"] for record in records] == ["evt-a", "evt-b"]
    assert event_ids == ("evt-a", "evt-b")
    with pytest.raises(ValueError):
        select_semantic_evidence(hits, max_events=0)


def test_non_finite_retrieval_scores_are_rejected_before_sorting() -> None:
    for bad in (float("nan"), float("inf"), float("-inf")):
        hits = [
            _hit(_snapshot("evt-good", service="api", message="valid evidence"), 0.5),
            _hit_with_scores(
                _snapshot("evt-bad", service="database", message="invalid evidence"),
                retrieval_score=bad,
                semantic_score=0.5,
            ),
        ]
        # One malformed hit rejects the whole selection; it is never dropped so
        # that the remaining hits could be ranked as if nothing were wrong.
        with pytest.raises(ValueError, match="retrieval_score for event 'evt-bad'"):
            select_semantic_evidence(hits)


def test_non_finite_semantic_scores_are_rejected() -> None:
    for bad in (float("nan"), float("inf"), float("-inf")):
        hits = [
            _hit_with_scores(
                _snapshot("evt-bad", service="api", message="invalid semantic score"),
                retrieval_score=0.5,
                semantic_score=bad,
            )
        ]
        with pytest.raises(ValueError, match="semantic_score for event 'evt-bad'"):
            select_semantic_evidence(hits)


def test_none_semantic_score_remains_accepted() -> None:
    hits = [
        _hit_with_scores(
            _snapshot("evt-lexical", service="api", message="no semantic similarity"),
            retrieval_score=0.25,
            semantic_score=None,
        )
    ]
    records, event_ids = select_semantic_evidence(hits)
    assert event_ids == ("evt-lexical",)
    assert records[0]["semantic_score"] is None
    assert records[0]["retrieval_score"] == 0.25


def test_numeric_string_scores_are_rejected() -> None:
    for field in ("retrieval_score", "semantic_score"):
        hits = [
            _hit_with_scores(
                _snapshot("evt-text", service="api", message="string score"),
                retrieval_score="0.5" if field == "retrieval_score" else 0.5,
                semantic_score="0.5" if field == "semantic_score" else 0.5,
            )
        ]
        # Numeric-looking strings are not parsed into scores.
        with pytest.raises(ValueError, match=f"{field} for event 'evt-text'.*got str"):
            select_semantic_evidence(hits)


def test_boolean_scores_are_rejected() -> None:
    for field in ("retrieval_score", "semantic_score"):
        hits = [
            _hit_with_scores(
                _snapshot("evt-bool", service="api", message="boolean score"),
                retrieval_score=True if field == "retrieval_score" else 0.5,
                semantic_score=True if field == "semantic_score" else 0.5,
            )
        ]
        # bool is an int subclass but never a meaningful retrieval score.
        with pytest.raises(ValueError, match=f"{field} for event 'evt-bool'.*got bool"):
            select_semantic_evidence(hits)


def test_integer_scores_remain_accepted() -> None:
    hits = [
        _hit_with_scores(
            _snapshot("evt-int", service="api", message="integer score"),
            retrieval_score=1,
            semantic_score=0,
        )
    ]
    records, event_ids = select_semantic_evidence(hits)
    assert event_ids == ("evt-int",)
    assert records[0]["retrieval_score"] == 1.0
    assert isinstance(records[0]["retrieval_score"], float)
    assert records[0]["semantic_score"] == 0.0


@pytest.mark.parametrize(
    ("retrieval_score", "semantic_score", "field"),
    [
        (float("nan"), 0.5, "retrieval_score"),
        (float("inf"), 0.5, "retrieval_score"),
        (float("-inf"), 0.5, "retrieval_score"),
        (0.5, float("nan"), "semantic_score"),
        (0.5, float("inf"), "semantic_score"),
        (0.5, float("-inf"), "semantic_score"),
    ],
)
def test_adapter_rejects_non_finite_scores_before_prompt_construction(
    retrieval_score: float, semantic_score: float, field: str
) -> None:
    retriever = RecordingRetriever(
        [
            _hit_with_scores(
                _snapshot("evt-bad", service="api", message="invalid score"),
                retrieval_score=retrieval_score,
                semantic_score=semantic_score,
            )
        ]
    )
    client = FakeLLMClient(_completion({"ranked_services": ["api"]}))
    adapter = SemanticOnlyLLMBaseline(client, retriever_factory=RecordingFactory(retriever))

    with pytest.raises(ValueError, match=field):
        adapter.run_case(_case_input())

    assert retriever.calls
    assert client.calls == []


def test_non_finite_scores_are_isolated_per_case_in_the_harness() -> None:
    fixture = _fixture(
        [
            IncidentCase(
                case_id="non-finite",
                split="smoke",
                description="LABEL_SENTINEL_DESCRIPTION",
                fault_type="cpu",
                root_cause_service="api",
                root_cause_event_id="evt-1",
                candidate_services=["api", "database"],
                log_lines=["2026-01-01 00:00:01 [ERROR] api: request timed out after 30s"],
            ),
            IncidentCase(
                case_id="after-non-finite",
                split="smoke",
                description="other",
                fault_type="disk",
                root_cause_service="database",
                root_cause_event_id="evt-2",
                candidate_services=["database", "api"],
                log_lines=["2026-01-01 00:00:02 [ERROR] database: connection refused"],
            ),
        ]
    )
    factory = SequencedFactory(
        [
            RecordingRetriever(
                [
                    _hit_with_scores(
                        _snapshot("evt-bad", service="api", message="invalid score"),
                        retrieval_score=float("nan"),
                        semantic_score=0.5,
                    )
                ]
            ),
            RecordingRetriever([]),
        ]
    )
    result = evaluate_fixture_with_adapter(
        fixture,
        SemanticOnlyLLMBaseline(
            FakeLLMClient(_completion({"ranked_services": ["database"]})),
            retriever_factory=factory,
        ),
        run_id="b2-non-finite",
    )
    assert [item.status for item in result.predictions] == ["error", "ok"]
    assert result.predictions[0].error_type == "ValueError"
    assert "retrieval_score" in (result.predictions[0].error_message or "")
    assert result.predictions[0].ranked_services == []
    assert result.predictions[1].status == "ok"
    assert result.predictions[1].ranked_services == ["database"]


def test_adapter_requires_a_semantic_encoder_or_retriever_factory() -> None:
    client = FakeLLMClient(_completion({"ranked_services": ["api"]}))
    with pytest.raises(ValueError, match="semantic encoder"):
        SemanticOnlyLLMBaseline(client)
    with pytest.raises(TypeError, match="retriever_factory"):
        SemanticOnlyLLMBaseline(client, retriever_factory="not-callable")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="semantic_encoder"):
        SemanticOnlyLLMBaseline(client, semantic_encoder=object())  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="LLMClient.complete"):
        SemanticOnlyLLMBaseline(object(), semantic_encoder=KeywordEncoder())  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SemanticOnlyLLMBaseline(
            client, semantic_encoder=KeywordEncoder(), max_evidence_events=0
        )
