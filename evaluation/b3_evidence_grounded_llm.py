"""B3 evidence-grounded LLM RCA adapter.

B3 is the evaluation adapter for the full evidence-grounded reasoning path. For
each label-free ``IncidentInput`` it:

1. parses the case's log lines with Member 1 ingestion and builds a Member 3
   ``EventStore`` / ``EventSnapshot`` index;
2. retrieves candidate evidence with Member 3's ``HybridEventRetriever``;
3. expands the retrieved services through the configured service dependency
   graph with Member 3's ``retrieve_dependency_context``;
4. selects candidate events deterministically from the case's
   ``candidate_services`` and assembles polarity-labelled ``EvidenceLink``
   records (temporal, dependency, semantic) for them;
5. builds an immutable ``EvidencePackage`` with ``EvidenceBuilder``;
6. asks Member 3's ``HypothesisGenerator`` for structured hypotheses;
7. verifies them with ``EvidenceVerifier`` and ranks them with
   ``rank_hypotheses``;
8. maps only eligible ranked hypotheses back to candidate services.

Every stage is injected or replaceable only for testing. B3 never falls back to
B1, B2 or a heuristic: a failing component raises instead of silently degrading.

Ground truth is never consulted. Retrieval, expansion, hypothesis generation,
verification and ranking all receive label-free data only; ``candidate_services``
constrains which events may become candidates and which services may be
returned, but the ground-truth root cause is never used as a filter or a hint.

Scores produced here are heuristic ranking aids. Temporal precedence, semantic
similarity and dependency paths are not proof of causality, and the verifier
never claims semantic or causal truth.
"""

from __future__ import annotations

import json
import math
import numbers
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

from evaluation.b1_direct_llm import _PROVIDER_TIMEOUT_MESSAGE, _is_provider_timeout
from evaluation.b2_semantic_only_llm import build_semantic_query
from evaluation.pipeline_adapter import ensure_incident_input
from evaluation.schemas import (
    IncidentInput,
    IncidentPrediction,
    ModelConfigSnapshot,
    TokenUsageRecord,
)
from src.evidence import EvidenceBuilder, EventStore, EvidenceLink
from src.evidence.schemas import EvidencePackage, EvidenceType, EventSnapshot
from src.llm import (
    PROMPT_VERSION as GENERATOR_PROMPT_VERSION,
    GenerationMetadata,
    HypothesisGenerationError,
    HypothesisGenerationResult,
    HypothesisGenerator,
    HypothesisResponse,
    LLMClient,
)
from src.log_intelligence import IngestConfig, ingest_lines
from src.rca.ranking import RCARankingResult, RankingWeights, rank_hypotheses
from src.retrieval import (
    HybridEventRetriever,
    RetrievalHit,
    ServiceDependencyIndex,
    retrieve_dependency_context,
)
from src.retrieval.event_retriever import SemanticEncoder
from src.verification import EvidenceVerificationReport, EvidenceVerifier

B3_METHOD_NAME = "B3_evidence_grounded_llm"
B3_PROMPT_VERSION = "b3-evidence-grounded-llm-v1"

# Member 1 normalizes severities onto this vocabulary; unknown values sort last.
_SEVERITY_PRIORITY = {"FATAL": 0, "ERROR": 1, "WARN": 2, "INFO": 3, "DEBUG": 4}
_SEVERITY_SCORE = {"FATAL": 1.0, "ERROR": 1.0, "WARN": 0.7, "INFO": 0.4, "DEBUG": 0.2}
_DEFAULT_SEVERITY_SCORE = 0.3
_DEPENDENCY_DIRECTION_CONTRACT = "source_service_depends_on_target_service"


class EvidenceGroundedError(RuntimeError):
    """Base class for B3 per-case component failures."""


class B3RetrievalError(EvidenceGroundedError):
    """Raised when Member 3 retrieval fails for one case.

    The message carries only the underlying exception type, never its text, so
    encoder or provider messages cannot copy credentials into artifacts.
    """


class B3DependencyExpansionError(EvidenceGroundedError):
    """Raised when Member 3 dependency expansion fails for one case."""


class B3InvalidModelOutput(json.JSONDecodeError):
    """Raised when hypothesis output fails the strict Member 3 contract.

    Subclasses ``json.JSONDecodeError`` so the shared evaluation harness records
    the case as ``invalid_output`` rather than a generic error, matching the
    B1/B2 handling of malformed structured model output.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message, "", 0)


class EvidenceGroundedGenerator(Protocol):
    """Minimal surface accepted from Member 3's ``HypothesisGenerator``."""

    def generate(self, package: EvidencePackage) -> HypothesisGenerationResult:
        """Return validated hypotheses for one evidence package."""


class EvidenceGroundedVerifier(Protocol):
    """Minimal surface accepted from Member 3's ``EvidenceVerifier``."""

    def verify(
        self, package: EvidencePackage, response: HypothesisResponse
    ) -> EvidenceVerificationReport:
        """Return a verification report for one package and response."""


@dataclass(frozen=True)
class _RelatedEvent:
    """One retrieved or expansion-retrieved event with its provenance."""

    event: EventSnapshot
    retrieval_score: float
    semantic_score: float | None
    dependency_paths: tuple[Any, ...] = ()


def _require_positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _require_unit_interval(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError(f"{name} must be a finite number between 0 and 1")
    number = float(value)
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise ValueError(f"{name} must be a finite number between 0 and 1")
    return number


def _require_finite_non_negative(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError(f"{name} must be a finite non-negative number")
    number = float(value)
    if not math.isfinite(number) or number < 0.0:
        raise ValueError(f"{name} must be a finite non-negative number")
    return number


def _severity_priority(severity: str | None) -> int:
    if not isinstance(severity, str):
        return len(_SEVERITY_PRIORITY)
    return _SEVERITY_PRIORITY.get(severity.strip().upper(), len(_SEVERITY_PRIORITY))


def _severity_score(severity: str | None) -> float:
    if not isinstance(severity, str):
        return _DEFAULT_SEVERITY_SCORE
    return _SEVERITY_SCORE.get(severity.strip().upper(), _DEFAULT_SEVERITY_SCORE)


def _parse_timestamp(value: str | None) -> datetime | None:
    """Parse Member 1's canonical timestamp without inventing a timezone."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _timestamp_sort_key(value: str | None) -> tuple[int, float]:
    parsed = _parse_timestamp(value)
    # Untimed events sort after timed ones; their relative order falls back to IDs.
    return (1, 0.0) if parsed is None else (0, parsed.timestamp())


class _TimeoutTrackingClient:
    """Wrap an injected client and remember whether its last call timed out.

    Member 3's ``HypothesisGenerator`` retries provider errors and re-raises a
    ``HypothesisGenerationError``, which would otherwise hide a timeout from the
    shared harness (and be recorded as a generic error). B3 reads this flag after
    a failed generation to normalize the case to ``timeout``. Only a boolean is
    recorded; no provider text is stored.
    """

    def __init__(self, client: LLMClient) -> None:
        self._client = client
        self.last_call_timed_out = False

    def complete(
        self,
        *,
        messages: Sequence[Mapping[str, str]],
        response_format: Mapping[str, Any],
        temperature: float = 0.0,
    ) -> Any:
        try:
            completion = self._client.complete(
                messages=messages,
                response_format=response_format,
                temperature=temperature,
            )
        except Exception as exc:  # timeout classification only; re-raised unchanged
            # Only ordinary provider errors are classified. Process-level exits
            # (KeyboardInterrupt, SystemExit, GeneratorExit) are not timeouts and
            # must propagate untouched.
            self.last_call_timed_out = _is_provider_timeout(exc)
            raise
        self.last_call_timed_out = False
        return completion


def _token_usage_from_generation(metadata: GenerationMetadata) -> TokenUsageRecord | None:
    """Map provider-reported generation usage without estimating missing counts."""
    prompt_tokens = metadata.prompt_tokens
    completion_tokens = metadata.completion_tokens
    if prompt_tokens is None and completion_tokens is None:
        return None
    total = (
        prompt_tokens + completion_tokens
        if prompt_tokens is not None and completion_tokens is not None
        else None
    )
    return TokenUsageRecord(
        input_tokens=prompt_tokens,
        output_tokens=completion_tokens,
        total_tokens=total,
        is_estimated=False,
    )


def _index_hits(hits: Sequence[RetrievalHit]) -> dict[str, RetrievalHit]:
    indexed: dict[str, RetrievalHit] = {}
    for hit in hits:
        indexed.setdefault(hit.event.event_id, hit)
    return indexed


def _related_pool(
    seed_hits: Sequence[RetrievalHit],
    expansion_hits: Sequence[Any],
) -> tuple[_RelatedEvent, ...]:
    """Order retrieved and expansion-retrieved events deterministically, deduped by ID."""
    by_id: dict[str, _RelatedEvent] = {}
    for hit in seed_hits:
        by_id.setdefault(
            hit.event.event_id,
            _RelatedEvent(
                event=hit.event,
                retrieval_score=float(hit.retrieval_score),
                semantic_score=(
                    float(hit.semantic_score) if hit.semantic_score is not None else None
                ),
            ),
        )
    for item in expansion_hits:
        hit = item.hit
        existing = by_id.get(hit.event.event_id)
        if existing is None:
            by_id[hit.event.event_id] = _RelatedEvent(
                event=hit.event,
                retrieval_score=float(hit.retrieval_score),
                semantic_score=(
                    float(hit.semantic_score) if hit.semantic_score is not None else None
                ),
                dependency_paths=tuple(item.paths),
            )
            continue
        if item.paths and not existing.dependency_paths:
            by_id[hit.event.event_id] = _RelatedEvent(
                event=existing.event,
                retrieval_score=existing.retrieval_score,
                semantic_score=existing.semantic_score,
                dependency_paths=tuple(item.paths),
            )
    return tuple(
        sorted(
            by_id.values(),
            key=lambda item: (
                -item.retrieval_score,
                item.event.event_id,
            ),
        )
    )


class EvidenceGroundedLLMBaseline:
    """Evidence-grounded RCA adapter implementing the ``TriageAdapter`` contract.

    Parameters
    ----------
    client:
        Injected ``LLMClient``. No provider or API key is created here.
    dependency_edges:
        Explicit ``(consumer, provider)`` service dependencies used to build the
        dependency index for expansion and dependency evidence. They are static
        configuration, not ground truth, and never derived from labels.
    semantic_encoder:
        Optional local encoder for the semantic retrieval channel. When omitted,
        retrieval is lexical-only (``semantic_weight`` is recorded as ``0.0``);
        this is a configured retrieval mode, not a silent fallback.
    retriever_factory, generator_factory, verifier_factory, ranker:
        Test seams replacing the Member 3 default for each stage. Defaults are
        the real components; nothing is replaced at runtime in production.
    """

    def __init__(
        self,
        client: LLMClient,
        *,
        dependency_edges: Sequence[tuple[str, str]] = (),
        dependency_link_score: float = 0.8,
        semantic_encoder: SemanticEncoder | Callable[[Sequence[str]], Any] | None = None,
        max_query_messages: int = 8,
        max_seed_hits: int = 10,
        max_candidate_events_per_service: int = 2,
        max_related_events: int = 12,
        max_temporal_gap_seconds: float = 300.0,
        min_semantic_score: float = 0.5,
        dependency_direction: Literal["providers", "consumers", "both"] = "providers",
        max_dependency_hops: int = 1,
        top_k_per_service: int = 2,
        max_dependency_services: int = 20,
        lexical_weight: float = 1.0,
        semantic_weight: float = 1.0,
        ranking_weights: RankingWeights | None = None,
        max_generation_attempts: int = 2,
        max_context_chars: int = 18_000,
        max_context_candidates: int = 20,
        max_evidence_items_per_candidate: int = 16,
        ingest_config: IngestConfig | None = None,
        method_name: str = B3_METHOD_NAME,
        retriever_factory: Callable[[tuple[EventSnapshot, ...]], Any] | None = None,
        generator_factory: Callable[[LLMClient], EvidenceGroundedGenerator] | None = None,
        verifier_factory: Callable[[EventStore], EvidenceGroundedVerifier] | None = None,
        ranker: Callable[..., RCARankingResult] | None = None,
    ) -> None:
        if not callable(getattr(client, "complete", None)):
            raise TypeError("client must implement LLMClient.complete")
        if semantic_encoder is not None and not (
            callable(getattr(semantic_encoder, "encode", None)) or callable(semantic_encoder)
        ):
            raise TypeError("semantic_encoder must expose encode(texts) or be callable")
        for name, factory in (
            ("retriever_factory", retriever_factory),
            ("generator_factory", generator_factory),
            ("verifier_factory", verifier_factory),
            ("ranker", ranker),
        ):
            if factory is not None and not callable(factory):
                raise TypeError(f"{name} must be callable")
        if dependency_direction not in {"providers", "consumers", "both"}:
            raise ValueError("dependency_direction must be providers, consumers, or both")
        if ingest_config is not None and not isinstance(ingest_config, IngestConfig):
            raise TypeError("ingest_config must be an IngestConfig")
        if ranking_weights is not None and not isinstance(ranking_weights, RankingWeights):
            raise TypeError("ranking_weights must be a RankingWeights")

        self._client = client
        self._tracking_client = _TimeoutTrackingClient(client)
        self._dependency_edges = _validate_dependency_edges(dependency_edges)
        self._dependency_link_score = _require_unit_interval(
            dependency_link_score, "dependency_link_score"
        )
        self._semantic_encoder = semantic_encoder
        self._max_query_messages = _require_positive_int(max_query_messages, "max_query_messages")
        self._max_seed_hits = _require_positive_int(max_seed_hits, "max_seed_hits")
        self._max_candidate_events_per_service = _require_positive_int(
            max_candidate_events_per_service, "max_candidate_events_per_service"
        )
        self._max_related_events = _require_positive_int(max_related_events, "max_related_events")
        self._max_temporal_gap_seconds = _require_finite_non_negative(
            max_temporal_gap_seconds, "max_temporal_gap_seconds"
        )
        self._min_semantic_score = _require_unit_interval(min_semantic_score, "min_semantic_score")
        self._dependency_direction = dependency_direction
        self._max_dependency_hops = _require_positive_int(max_dependency_hops, "max_dependency_hops")
        self._top_k_per_service = _require_positive_int(top_k_per_service, "top_k_per_service")
        self._max_dependency_services = _require_positive_int(
            max_dependency_services, "max_dependency_services"
        )
        self._lexical_weight = _require_finite_non_negative(lexical_weight, "lexical_weight")
        requested_semantic_weight = _require_finite_non_negative(
            semantic_weight, "semantic_weight"
        )
        if self._lexical_weight == 0.0 and requested_semantic_weight == 0.0:
            raise ValueError("at least one retrieval weight must be positive")
        # Retrieval must be able to run without an encoder; this is configured,
        # not an implicit downgrade, and it is recorded in the config snapshot.
        self._semantic_weight = (
            requested_semantic_weight if semantic_encoder is not None else 0.0
        )
        # Validate the *effective* pair: dropping the semantic weight for a
        # missing encoder must never leave retrieval with no signal at all.
        if self._lexical_weight == 0.0 and self._semantic_weight == 0.0:
            raise ValueError(
                "effective retrieval weights are both zero: without a semantic_encoder "
                "lexical_weight must be positive"
            )
        self._ranking_weights = ranking_weights or RankingWeights()
        self._max_generation_attempts = _require_positive_int(
            max_generation_attempts, "max_generation_attempts"
        )
        self._max_context_chars = _require_positive_int(max_context_chars, "max_context_chars")
        self._max_context_candidates = _require_positive_int(
            max_context_candidates, "max_context_candidates"
        )
        self._max_evidence_items_per_candidate = _require_positive_int(
            max_evidence_items_per_candidate, "max_evidence_items_per_candidate"
        )
        self._ingest_config = ingest_config or IngestConfig()
        self._method_name = method_name
        self._retriever_factory = retriever_factory
        self._generator_factory = generator_factory
        self._verifier_factory = verifier_factory
        self._ranker = ranker

    def config_snapshot(self) -> ModelConfigSnapshot:
        return ModelConfigSnapshot(
            method_name=self._method_name,
            provider="injected_llm_client",
            model_name=None,
            prompt_version=B3_PROMPT_VERSION,
            temperature=0.0,
            extra_params={
                "response_format": "json_object",
                "uses_ground_truth": False,
                "fallback_component": None,
                "generator_prompt_version": GENERATOR_PROMPT_VERSION,
                "retrieval_component": "src.retrieval.HybridEventRetriever",
                "retrieval_weights": {
                    "lexical": self._lexical_weight,
                    "semantic": self._semantic_weight,
                },
                "uses_dependency_expansion": True,
                "dependency_edges": [list(edge) for edge in self._dependency_edges],
                "max_dependency_hops": self._max_dependency_hops,
                "uses_hypothesis_generation": True,
                "uses_verification": True,
                "uses_rca_ranking": True,
                "max_evidence_events": self._max_related_events,
                "max_candidate_events_per_service": self._max_candidate_events_per_service,
                "max_context_chars": self._max_context_chars,
                "max_generation_attempts": self._max_generation_attempts,
            },
        )

    def run_case(self, case: IncidentInput) -> IncidentPrediction:
        case = ensure_incident_input(case)
        self._tracking_client.last_call_timed_out = False
        started = time.perf_counter()

        store = self._ingest_events(case)
        events = tuple(store.require(event_id) for event_id in store.ids())
        query = build_semantic_query(
            events, case.log_lines, max_messages=self._max_query_messages
        )
        retriever, seed_hits = self._search(case, events, query)
        expansion = self._expand(case, retriever, query, seed_hits)
        related = _related_pool(seed_hits, expansion.hits if expansion is not None else ())

        candidate_events = self._select_candidates(case, events, seed_hits, expansion)
        links = self._build_links(candidate_events, related)
        severity_scores = {
            event.event_id: _severity_score(event.severity) for event in candidate_events
        }
        package = EvidenceBuilder(store).build_package(
            case.case_id,
            [event.event_id for event in candidate_events],
            links,
            severity_scores=severity_scores,
        )

        if package.candidates:
            generation = self._generate(case, package)
            response = generation.response
            token_usage = _token_usage_from_generation(generation.metadata)
            model = generation.metadata.model
            attempts = generation.metadata.attempts
            generation_metadata = generation.metadata
        else:
            # No event matched any candidate service: abstain deterministically
            # instead of asking a model to invent a candidate.
            response = HypothesisResponse(
                incident_id=case.case_id,
                status="insufficient_evidence",
                hypotheses=(),
                message="No event matched the case candidate services; hypothesis generation was skipped.",
            )
            token_usage = None
            model = None
            attempts = 0
            generation_metadata = None

        verification = self._verify(store, package, response)
        ranking = self._rank(package, response, verification)
        ranked_services = _ranked_services(ranking, store, case.candidate_services)
        cited_event_ids = sorted(
            {
                event_id
                for hypothesis in verification.hypotheses
                for event_id in hypothesis.valid_cited_event_ids
            }
        )
        elapsed_ms = (time.perf_counter() - started) * 1000.0

        return IncidentPrediction(
            case_id=case.case_id,
            status="ok",
            ranked_services=ranked_services,
            # Only IDs the verifier accepted as valid citations are reported.
            cited_event_ids=cited_event_ids,
            explanation=None,
            latency_ms=round(elapsed_ms, 4),
            token_usage=token_usage,
            raw_output=self._raw_output(
                case=case,
                n_indexed_events=len(events),
                seed_hits=seed_hits,
                expansion=expansion,
                related=related,
                candidate_events=candidate_events,
                links=links,
                package=package,
                response=response,
                verification=verification,
                ranking=ranking,
                model=model,
                attempts=attempts,
                metadata=generation_metadata,
            ),
        )

    def _ingest_events(self, case: IncidentInput) -> EventStore:
        """Parse this case's label-free log lines with Member 1's ingestion."""
        ingest = ingest_lines(
            case.log_lines, source_name=case.case_id, config=self._ingest_config
        )
        return EventStore(ingest.events)

    def _build_retriever(self, events: tuple[EventSnapshot, ...]) -> Any:
        if self._retriever_factory is not None:
            retriever = self._retriever_factory(events)
        else:
            retriever = HybridEventRetriever(events, semantic_encoder=self._semantic_encoder)
        if not callable(getattr(retriever, "search", None)):
            raise TypeError("retriever must expose search(query, ...)")
        return retriever

    def _search(
        self, case: IncidentInput, events: tuple[EventSnapshot, ...], query: str
    ) -> tuple[Any, tuple[RetrievalHit, ...]]:
        """Build the index and run Member 3 retrieval, mapping failures per case.

        Index construction is inside the guarded block so an encoder or factory
        failure is reported as a retrieval failure for this case only.
        """
        try:
            retriever = self._build_retriever(events)
            raw_hits = retriever.search(
                query,
                top_k=self._max_seed_hits,
                services=None,
                severities=None,
                lexical_weight=self._lexical_weight,
                semantic_weight=self._semantic_weight,
            )
        except (MemoryError, NotImplementedError):
            raise
        except Exception as exc:
            if _is_provider_timeout(exc):
                raise TimeoutError(_PROVIDER_TIMEOUT_MESSAGE) from exc
            raise B3RetrievalError(
                f"evidence retrieval failed for case {case.case_id!r} ({type(exc).__name__})"
            ) from exc

        if isinstance(raw_hits, (str, bytes)) or not isinstance(raw_hits, Sequence):
            raise TypeError("retriever.search must return a sequence of RetrievalHit values")
        hits: list[RetrievalHit] = []
        for hit in raw_hits:
            if not isinstance(hit, RetrievalHit):
                raise TypeError("retriever.search must return only RetrievalHit values")
            if not isinstance(hit.event, EventSnapshot):
                raise TypeError("retrieval hit event must be an EventSnapshot")
            if isinstance(hit.retrieval_score, bool) or not isinstance(
                hit.retrieval_score, numbers.Real
            ):
                raise ValueError("retrieval hit retrieval_score must be a finite number")
            score = float(hit.retrieval_score)
            if not math.isfinite(score):
                raise ValueError("retrieval hit retrieval_score must be finite")
            if hit.semantic_score is not None:
                if isinstance(hit.semantic_score, bool) or not isinstance(
                    hit.semantic_score, numbers.Real
                ):
                    raise ValueError("retrieval hit semantic_score must be a finite number")
                if not math.isfinite(float(hit.semantic_score)):
                    raise ValueError("retrieval hit semantic_score must be finite")
            hits.append(hit)
        return retriever, tuple(hits)

    def _expand(
        self,
        case: IncidentInput,
        retriever: Any,
        query: str,
        seed_hits: Sequence[RetrievalHit],
    ) -> Any | None:
        """Expand retrieved services through the configured dependency graph.

        With no retrieved seed events there is no seed service, so expansion is
        skipped rather than invoked against an empty seed set.
        """
        if not self._dependency_edges or not seed_hits:
            return None
        index = ServiceDependencyIndex.from_payload(
            {
                "directed": True,
                "nodes": [{"id": service} for service in sorted(_dependency_nodes(self._dependency_edges))],
                "edges": [
                    {
                        "consumer": consumer,
                        "provider": provider,
                        "confidence": self._dependency_link_score,
                        "observation_count": 0,
                        "dependency_direction": "consumer_to_provider",
                        "source": "b3_configured_dependency_edges",
                    }
                    for consumer, provider in self._dependency_edges
                ],
            }
        )
        try:
            return retrieve_dependency_context(
                retriever,
                query,
                seed_hits,
                index,
                direction=self._dependency_direction,
                max_hops=self._max_dependency_hops,
                top_k_per_service=self._top_k_per_service,
                max_services=self._max_dependency_services,
            )
        except (MemoryError, NotImplementedError):
            raise
        except Exception as exc:
            if _is_provider_timeout(exc):
                raise TimeoutError(_PROVIDER_TIMEOUT_MESSAGE) from exc
            raise B3DependencyExpansionError(
                f"dependency expansion failed for case {case.case_id!r} ({type(exc).__name__})"
            ) from exc

    def _select_candidates(
        self,
        case: IncidentInput,
        events: Sequence[EventSnapshot],
        seed_hits: Sequence[RetrievalHit],
        expansion: Any | None,
    ) -> tuple[EventSnapshot, ...]:
        """Pick candidate events per candidate service from label-free data only.

        ``candidate_services`` is a prediction-time input, not a label. Ordering
        uses severity, retrieval score, timestamp and event ID; the ground-truth
        root cause never influences selection.
        """
        scores = _index_hits(seed_hits)
        if expansion is not None:
            for item in expansion.hits:
                scores.setdefault(item.hit.event.event_id, item.hit)

        by_service: dict[str, list[EventSnapshot]] = {}
        for event in events:
            if isinstance(event.service, str) and event.service:
                by_service.setdefault(event.service, []).append(event)

        selected: list[EventSnapshot] = []
        seen: set[str] = set()
        for service in case.candidate_services:
            rows = by_service.get(service, [])
            ordered = sorted(
                rows,
                key=lambda event: (
                    _severity_priority(event.severity),
                    -float(scores[event.event_id].retrieval_score)
                    if event.event_id in scores
                    else 0.0,
                    _timestamp_sort_key(event.timestamp_iso),
                    event.event_id,
                ),
            )
            for event in ordered[: self._max_candidate_events_per_service]:
                if event.event_id in seen:
                    continue
                seen.add(event.event_id)
                selected.append(event)
        return tuple(selected)

    def _build_links(
        self,
        candidates: Sequence[EventSnapshot],
        related: Sequence[_RelatedEvent],
    ) -> tuple[EvidenceLink, ...]:
        """Assemble polarity-labelled evidence links for each candidate event."""
        links: list[EvidenceLink] = []
        for candidate in candidates:
            candidate_time = _parse_timestamp(candidate.timestamp_iso)
            for item in related:
                event = item.event
                if event.event_id == candidate.event_id:
                    continue
                links.extend(
                    self._temporal_links(candidate, candidate_time, item)
                )
                links.extend(self._dependency_links(candidate, candidate_time, item))
                links.extend(self._semantic_links(candidate, item))
        return tuple(links)

    def _temporal_links(
        self,
        candidate: EventSnapshot,
        candidate_time: datetime | None,
        item: _RelatedEvent,
    ) -> list[EvidenceLink]:
        """Link evidence that strictly precedes the candidate within the gap bound."""
        if candidate_time is None or self._max_temporal_gap_seconds <= 0.0:
            return []
        related_time = _parse_timestamp(item.event.timestamp_iso)
        if related_time is None:
            return []
        delta = (candidate_time - related_time).total_seconds()
        # Strict precedence: an equal timestamp is simultaneous, not evidence of
        # ordering, so delta == 0.0 must not produce a temporal link.
        if delta <= 0.0 or delta > self._max_temporal_gap_seconds:
            return []
        score = 1.0 - (delta / self._max_temporal_gap_seconds)
        score = round(max(0.0, min(1.0, score)), 8)
        if score <= 0.0:
            return []
        return [
            EvidenceLink(
                source_event_id=item.event.event_id,
                target_event_id=candidate.event_id,
                candidate_event_id=candidate.event_id,
                evidence_type=EvidenceType.TEMPORAL,
                polarity="supporting",
                score=score,
                relation="precedes_candidate",
                # The verifier checks this delta against both timestamps exactly.
                metadata={"time_delta_seconds": delta},
            )
        ]

    def _dependency_links(
        self,
        candidate: EventSnapshot,
        candidate_time: datetime | None,
        item: _RelatedEvent,
    ) -> list[EvidenceLink]:
        """Link a related event reached through a configured dependency path.

        A provider event that precedes the candidate supports it; a provider
        event that follows it cannot have caused it and is recorded as
        contradicting. Polarity is a documented ordering rule, not causal proof.
        """
        if not item.dependency_paths:
            return []
        candidate_service = candidate.service
        if not isinstance(candidate_service, str) or not candidate_service:
            return []
        related_service = item.event.service
        if not isinstance(related_service, str) or not related_service:
            return []
        if related_service == candidate_service:
            return []
        if candidate_time is None:
            return []
        related_time = _parse_timestamp(item.event.timestamp_iso)
        if related_time is None:
            return []

        # Only a path that starts at the candidate service, ends at the related
        # event's service and traverses every edge in the consumer-to-provider
        # direction is a dependency of the candidate. Reverse and mixed-direction
        # paths are reachability results, not dependencies, so they are excluded
        # before selection instead of being labelled with the forward contract.
        valid_paths = [
            path
            for path in item.dependency_paths
            if path.seed_service == candidate_service
            and path.target_service == related_service
            and path.edges
            and all(step.traversal == "consumer_to_provider" for step in path.edges)
        ]
        if not valid_paths:
            return []
        path = min(
            valid_paths,
            key=lambda item_path: (
                len(item_path.edges),
                item_path.seed_service,
                item_path.service_path,
            ),
        )
        polarity = "supporting" if related_time <= candidate_time else "contradicting"
        return [
            EvidenceLink(
                source_event_id=candidate.event_id,
                target_event_id=item.event.event_id,
                candidate_event_id=candidate.event_id,
                evidence_type=EvidenceType.DEPENDENCY,
                polarity=polarity,
                score=self._dependency_link_score,
                relation="service_dependency",
                metadata={
                    "source_service": candidate_service,
                    "dependency_service": related_service,
                    "dependency_direction": _DEPENDENCY_DIRECTION_CONTRACT,
                    "dependency_hops": len(path.edges),
                },
            )
        ]

    def _semantic_links(
        self,
        candidate: EventSnapshot,
        item: _RelatedEvent,
    ) -> list[EvidenceLink]:
        """Record text similarity as semantic evidence, never as causal proof.

        The Member 3 verifier cannot recompute embeddings, so it marks these
        relationships unverifiable and the ranker excludes them from scoring.
        """
        similarity = item.semantic_score
        if similarity is None or similarity < self._min_semantic_score:
            return []
        return [
            EvidenceLink(
                source_event_id=item.event.event_id,
                target_event_id=candidate.event_id,
                candidate_event_id=candidate.event_id,
                evidence_type=EvidenceType.SEMANTIC,
                polarity="supporting",
                score=round(min(1.0, max(0.0, float(similarity))), 8),
                relation="semantic_similarity",
                metadata={"semantic_score": float(similarity)},
            )
        ]

    def _generate(self, case: IncidentInput, package: EvidencePackage) -> HypothesisGenerationResult:
        """Generate hypotheses, mapping timeouts and invalid output explicitly."""
        generator = self._build_generator()
        try:
            return generator.generate(package)
        except (MemoryError, NotImplementedError):
            raise
        except HypothesisGenerationError as exc:
            if self._tracking_client.last_call_timed_out:
                raise TimeoutError(_PROVIDER_TIMEOUT_MESSAGE) from exc
            if str(exc.last_error).startswith("Invalid structured response"):
                raise B3InvalidModelOutput(
                    f"hypothesis generation for case {case.case_id!r} failed strict validation"
                ) from exc
            raise

    def _build_generator(self) -> EvidenceGroundedGenerator:
        if self._generator_factory is not None:
            generator = self._generator_factory(self._tracking_client)  # type: ignore[arg-type]
        else:
            generator = HypothesisGenerator(
                self._tracking_client,  # type: ignore[arg-type]
                max_attempts=self._max_generation_attempts,
                max_context_chars=self._max_context_chars,
                max_candidates=self._max_context_candidates,
                max_evidence_items_per_candidate=self._max_evidence_items_per_candidate,
            )
        if not callable(getattr(generator, "generate", None)):
            raise TypeError("generator must expose generate(package)")
        return generator

    def _verify(
        self,
        store: EventStore,
        package: EvidencePackage,
        response: HypothesisResponse,
    ) -> EvidenceVerificationReport:
        verifier = (
            self._verifier_factory(store)
            if self._verifier_factory is not None
            else EvidenceVerifier(store)
        )
        if not callable(getattr(verifier, "verify", None)):
            raise TypeError("verifier must expose verify(package, response)")
        return verifier.verify(package, response)

    def _rank(
        self,
        package: EvidencePackage,
        response: HypothesisResponse,
        verification: EvidenceVerificationReport,
    ) -> RCARankingResult:
        if self._ranker is not None:
            return self._ranker(package, response, verification)
        return rank_hypotheses(
            package, response, verification, weights=self._ranking_weights
        )

    def _raw_output(
        self,
        *,
        case: IncidentInput,
        n_indexed_events: int,
        seed_hits: Sequence[RetrievalHit],
        expansion: Any | None,
        related: Sequence[_RelatedEvent],
        candidate_events: Sequence[EventSnapshot],
        links: Sequence[EvidenceLink],
        package: EvidencePackage,
        response: HypothesisResponse,
        verification: EvidenceVerificationReport,
        ranking: RCARankingResult,
        model: str | None,
        attempts: int,
        metadata: GenerationMetadata | None,
    ) -> dict[str, Any]:
        """Deterministic, secret-free artifact metadata for one case."""
        services_by_candidate = {
            candidate.candidate_event_id: candidate.candidate.service
            for candidate in package.candidates
        }
        supporting_ids = sorted(
            {
                item.event_id
                for candidate in package.candidates
                for item in candidate.evidence_items
                if item.polarity == "supporting"
            }
        )
        contradicting_ids = sorted(
            {
                item.event_id
                for candidate in package.candidates
                for item in candidate.evidence_items
                if item.polarity == "contradicting"
            }
        )
        payload: dict[str, Any] = {
            "prompt_version": B3_PROMPT_VERSION,
            "generator_prompt_version": GENERATOR_PROMPT_VERSION,
            "model": model,
            "temperature": 0.0,
            "response_format": "json_object",
            "retrieval": {
                "component": "src.retrieval.HybridEventRetriever",
                "lexical_weight": self._lexical_weight,
                "semantic_weight": self._semantic_weight,
                "semantic_encoder_name": _encoder_name(self._semantic_encoder),
                "n_indexed_events": n_indexed_events,
                "n_seed_hits": len(seed_hits),
                "seed_event_ids": [hit.event.event_id for hit in seed_hits],
                "n_related_events": len(related),
            },
            "dependency_expansion": (
                None
                if expansion is None
                else {
                    "component": "src.retrieval.retrieve_dependency_context",
                    "direction": expansion.direction,
                    "max_hops": expansion.max_hops,
                    "seed_services": list(expansion.seed_services),
                    "matched_seed_services": list(expansion.matched_seed_services),
                    "unmatched_seed_services": list(expansion.unmatched_seed_services),
                    "expanded_services": [item.service for item in expansion.expanded_services],
                    "omitted_expanded_service_count": expansion.omitted_expanded_service_count,
                    "graph_provenance_sources": list(expansion.graph_provenance_sources),
                    "n_expansion_hits": len(expansion.hits),
                }
            ),
            "evidence": {
                "component": "src.evidence.EvidenceBuilder",
                "candidate_event_ids": [event.event_id for event in candidate_events],
                "candidate_services": services_by_candidate,
                "n_links": len(links),
                "n_evidence_items": sum(
                    len(candidate.evidence_items) for candidate in package.candidates
                ),
                "supporting_event_ids": supporting_ids,
                "contradicting_event_ids": contradicting_ids,
            },
            "generation": {
                "status": response.status,
                "n_hypotheses": len(response.hypotheses),
                "attempts": attempts,
                "llm_invoked": attempts > 0,
                "context_truncated": (
                    metadata.context_truncated if metadata is not None else None
                ),
                "omitted_candidate_count": (
                    metadata.omitted_candidate_count if metadata is not None else None
                ),
                "omitted_evidence_item_count": (
                    metadata.omitted_evidence_item_count if metadata is not None else None
                ),
            },
            "verification": {
                "component": "src.verification.EvidenceVerifier",
                "status": verification.status,
                "summary": verification.summary.model_dump(mode="json"),
                "hypothesis_statuses": {
                    item.hypothesis_id: item.status for item in verification.hypotheses
                },
            },
            "ranking": {
                "component": "src.rca.rank_hypotheses",
                "status": ranking.status,
                "ranked": [
                    {
                        "rank": item.rank,
                        "hypothesis_id": item.hypothesis_id,
                        "candidate_event_id": item.candidate_event_id,
                        "service": services_by_candidate.get(item.candidate_event_id),
                        "verification_status": item.verification_status,
                        "heuristic_score": item.heuristic_score,
                        "eligible_for_recommendation": item.eligible_for_recommendation,
                    }
                    for item in ranking.ranked_hypotheses
                ],
            },
            "candidate_services": list(case.candidate_services),
        }
        return payload


def _encoder_name(encoder: Any) -> str | None:
    if encoder is None:
        return None
    name = (
        getattr(encoder, "model_name", None)
        or getattr(encoder, "name", None)
        or type(encoder).__name__
    )
    return name if isinstance(name, str) and name.strip() else type(encoder).__name__


def _dependency_nodes(edges: Sequence[tuple[str, str]]) -> set[str]:
    nodes: set[str] = set()
    for consumer, provider in edges:
        nodes.update((consumer, provider))
    return nodes


def _validate_dependency_edges(edges: Sequence[tuple[str, str]]) -> tuple[tuple[str, str], ...]:
    if isinstance(edges, (str, bytes)) or not isinstance(edges, Sequence):
        raise TypeError("dependency_edges must be a sequence of (consumer, provider) pairs")
    validated: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for index, edge in enumerate(edges):
        if isinstance(edge, (str, bytes)) or not isinstance(edge, Sequence) or len(edge) != 2:
            raise ValueError(f"dependency_edges[{index}] must be a (consumer, provider) pair")
        consumer, provider = edge
        for name, value in (("consumer", consumer), ("provider", provider)):
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValueError(
                    f"dependency_edges[{index}] {name} must be a non-blank, trimmed service name"
                )
        if consumer == provider:
            raise ValueError(f"dependency_edges[{index}] cannot be a self-dependency")
        if (consumer, provider) in seen:
            raise ValueError(f"duplicate dependency edge: {(consumer, provider)!r}")
        seen.add((consumer, provider))
        validated.append((consumer, provider))
    return tuple(validated)


def _ranked_services(
    ranking: RCARankingResult,
    store: EventStore,
    candidate_services: Sequence[str],
) -> list[str]:
    """Map eligible ranked hypotheses to candidate services, preserving rank order."""
    allowed = list(candidate_services)
    ranked: list[str] = []
    for item in ranking.ranked_hypotheses:
        if not item.eligible_for_recommendation:
            continue
        event = store.get(item.candidate_event_id)
        service = event.service if event is not None else None
        if not isinstance(service, str) or service not in allowed:
            continue
        if service in ranked:
            continue
        ranked.append(service)
    return ranked
