"""Deterministic non-LLM RCA baselines and pending LLM baseline specifications.

Operational baselines in this module (B1 ``MajorityServiceBaseline``, B2
``FirstErrorTimestampBaseline``, B3 ``KeywordSeverityHeuristicBaseline``)
implement ``evaluation.pipeline_adapter.TriageAdapter`` so they can be
evaluated fairly against the same label-free ``IncidentInput`` inputs and
``EvaluationResult`` schema using ``src.log_intelligence`` event ingestion.

Member 3's integrated pipeline is implemented in ``src.pipeline.incident_runner``
(``run_incident_pipeline``) and ``src.evaluation.blind_predictions``. The
experimental LLM baselines (``B1_direct_llm``, ``B2_semantic_only_llm``,
``B3_evidence_grounded_llm``) remain explicitly gated in ``PENDING_RCA_BASELINES``
until their Member 4 evaluation adapters are implemented and wired into the
experiment runner.
"""
from __future__ import annotations

import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from evaluation.pipeline_adapter import ensure_incident_input
from evaluation.schemas import (
    GroundTruth,
    IncidentCase,
    IncidentInput,
    IncidentPrediction,
    ModelConfigSnapshot,
)
from src.log_intelligence import IngestConfig, ingest_lines, normalize_severity

_SEVERITY_WEIGHTS: dict[str, float] = {
    "FATAL": 4.0,
    "CRITICAL": 4.0,
    "ERROR": 3.0,
    "WARN": 1.0,
    "WARNING": 1.0,
}

_FAULT_KEYWORDS: tuple[str, ...] = (
    "timeout",
    "timed out",
    "exhausted",
    "failed",
    "refused",
    "unauthorized",
    "401",
    "503",
    "crash",
    "invalid",
    "reset",
    "overload",
    "eviction",
)


class MajorityServiceBaseline:
    """Naive baseline ranking candidate services by training-split root-cause frequency."""

    def __init__(
        self,
        train_cases: Sequence[GroundTruth | IncidentCase] = (),
        *,
        method_name: str = "baseline_majority_service",
    ) -> None:
        if not train_cases:
            raise ValueError(
                "MajorityServiceBaseline requires a non-empty training split (split='train'); "
                "cannot fit on empty training data."
            )
        non_train = [case.case_id for case in train_cases if case.split != "train"]
        if non_train:
            raise ValueError(
                "MajorityServiceBaseline must fit exclusively on split='train' cases; "
                f"received non-train cases: {non_train}"
            )
        train_ids = [case.case_id for case in train_cases]
        if len(set(train_ids)) != len(train_ids):
            raise ValueError("MajorityServiceBaseline train_cases must have unique case_id values")

        self._method_name = method_name
        self._train_case_ids: tuple[str, ...] = tuple(train_ids)
        self._counts: Counter[str] = Counter(
            case.root_cause_service for case in train_cases
        )

    @property
    def train_case_ids(self) -> tuple[str, ...]:
        """Return the exact training case IDs used to fit this baseline."""
        return self._train_case_ids

    @property
    def class_counts(self) -> dict[str, int]:
        """Return a copy of the fitted training-split root-cause counts."""
        return dict(self._counts)

    def config_snapshot(self) -> ModelConfigSnapshot:
        return ModelConfigSnapshot(
            method_name=self._method_name,
            provider="deterministic_baseline",
            model_name="majority_service",
            model_version="1.0",
            extra_params={
                "n_train_cases": sum(self._counts.values()),
                "train_case_ids": list(self._train_case_ids),
            },
        )

    def run_case(self, case: IncidentInput) -> IncidentPrediction:
        case = ensure_incident_input(case)
        t0 = time.perf_counter()
        ranked = sorted(
            case.candidate_services,
            key=lambda svc: (-self._counts.get(svc, 0), case.candidate_services.index(svc)),
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return IncidentPrediction(
            case_id=case.case_id,
            status="ok",
            ranked_services=ranked,
            cited_event_ids=[],
            explanation="Ranked by training-split root-cause service frequency.",
            latency_ms=round(elapsed_ms, 4),
            raw_output={"service_frequencies": {s: self._counts.get(s, 0) for s in ranked}},
        )


def _parse_iso_timestamp(ts: str | None) -> float | None:
    """Parse a LogEvent UTC ISO-8601 timestamp into a sortable POSIX float."""
    if not ts or not isinstance(ts, str):
        return None
    raw = ts.strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _canonical_severity(raw: str | None) -> str | None:
    """Normalize severity using Member 1/3's canonical severity mapping."""
    if raw is None or not isinstance(raw, str):
        return None
    normalized = normalize_severity(raw)
    if normalized is not None:
        return normalized
    cleaned = raw.strip().upper()
    return cleaned or None


class FirstErrorTimestampBaseline:
    """Deterministic baseline ranking services by earliest ERROR/WARN event timestamp."""

    def __init__(self, *, method_name: str = "baseline_first_error_timestamp") -> None:
        self._method_name = method_name

    def config_snapshot(self) -> ModelConfigSnapshot:
        return ModelConfigSnapshot(
            method_name=self._method_name,
            provider="deterministic_baseline",
            model_name="first_error_timestamp",
            model_version="1.0",
        )

    def run_case(self, case: IncidentInput) -> IncidentPrediction:
        case = ensure_incident_input(case)
        t0 = time.perf_counter()
        ingest = ingest_lines(case.log_lines, source_name=case.case_id, config=IngestConfig())
        candidate_set = set(case.candidate_services)

        earliest_error: dict[str, tuple[tuple[int, float, int], str]] = {}
        earliest_warn: dict[str, tuple[tuple[int, float, int], str]] = {}
        for idx, event in enumerate(ingest.events):
            svc = event.service
            if svc not in candidate_set:
                continue
            parsed_ts = _parse_iso_timestamp(event.timestamp_iso)
            event_key: tuple[int, float, int] = (
                (0, parsed_ts, idx) if parsed_ts is not None else (1, 0.0, idx)
            )
            sev = _canonical_severity(event.severity)
            if sev in {"ERROR", "FATAL", "CRITICAL"}:
                if svc not in earliest_error or event_key < earliest_error[svc][0]:
                    earliest_error[svc] = (event_key, event.event_id)
            elif sev in {"WARN", "WARNING"}:
                if svc not in earliest_warn or event_key < earliest_warn[svc][0]:
                    earliest_warn[svc] = (event_key, event.event_id)

        def _sort_key(svc: str) -> tuple[int, tuple[int, float, int], int]:
            cand_idx = case.candidate_services.index(svc)
            if svc in earliest_error:
                return (0, earliest_error[svc][0], cand_idx)
            if svc in earliest_warn:
                return (1, earliest_warn[svc][0], cand_idx)
            return (2, (2, 0.0, 0), cand_idx)

        ranked = sorted(case.candidate_services, key=_sort_key)
        cited = [
            earliest_error[svc][1]
            for svc in ranked
            if svc in earliest_error
        ][:2]
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return IncidentPrediction(
            case_id=case.case_id,
            status="ok",
            ranked_services=ranked,
            cited_event_ids=cited,
            explanation="Ranked by earliest parsed ERROR/WARN timestamp per candidate service.",
            latency_ms=round(elapsed_ms, 4),
            raw_output={
                "parser": ingest.parser,
                "n_parsed_events": len(ingest.events),
                "n_parse_failures": len(ingest.failures),
                "matched_error_services": [svc for svc in ranked if svc in earliest_error],
                "matched_warn_services": [svc for svc in ranked if svc in earliest_warn],
            },
        )


class KeywordSeverityHeuristicBaseline:
    """Deterministic heuristic scoring candidate services by severity and fault keywords."""

    def __init__(
        self,
        *,
        method_name: str = "baseline_keyword_severity",
        use_severity: bool = True,
        use_keywords: bool = True,
    ) -> None:
        if not use_severity and not use_keywords:
            raise ValueError("at least one of use_severity or use_keywords must be True")
        self._method_name = method_name
        self._use_severity = use_severity
        self._use_keywords = use_keywords

    def config_snapshot(self) -> ModelConfigSnapshot:
        return ModelConfigSnapshot(
            method_name=self._method_name,
            provider="deterministic_baseline",
            model_name="keyword_severity_heuristic",
            model_version="1.0",
            extra_params={
                "use_severity": self._use_severity,
                "use_keywords": self._use_keywords,
                "n_keywords": len(_FAULT_KEYWORDS) if self._use_keywords else 0,
            },
        )

    def run_case(self, case: IncidentInput) -> IncidentPrediction:
        case = ensure_incident_input(case)
        t0 = time.perf_counter()
        ingest = ingest_lines(case.log_lines, source_name=case.case_id, config=IngestConfig())
        scores: dict[str, float] = {svc: 0.0 for svc in case.candidate_services}
        first_seen: dict[str, int] = {}
        top_events: dict[str, list[str]] = {svc: [] for svc in case.candidate_services}

        for idx, event in enumerate(ingest.events):
            svc = event.service
            if svc not in scores:
                continue
            sev = _canonical_severity(event.severity)
            sev_score = _SEVERITY_WEIGHTS.get(sev, 0.0) if (self._use_severity and sev) else 0.0
            searchable = " ".join(
                part for part in (event.message, event.template or "", event.raw) if part
            ).lower()
            kw_hits = sum(1 for kw in _FAULT_KEYWORDS if kw in searchable) if self._use_keywords else 0
            event_score = sev_score + (1.5 * kw_hits)
            if event_score > 0:
                scores[svc] += event_score
                first_seen.setdefault(svc, idx)
                top_events[svc].append(event.event_id)

        ranked = sorted(
            case.candidate_services,
            key=lambda svc: (
                -scores[svc],
                first_seen.get(svc, 10**9),
                case.candidate_services.index(svc),
            ),
        )
        cited = top_events[ranked[0]][:3] if ranked else []
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return IncidentPrediction(
            case_id=case.case_id,
            status="ok",
            ranked_services=ranked,
            cited_event_ids=cited,
            explanation=(
                f"Ranked by deterministic heuristic "
                f"(use_severity={self._use_severity}, use_keywords={self._use_keywords})."
            ),
            latency_ms=round(elapsed_ms, 4),
            raw_output={
                "parser": ingest.parser,
                "n_parsed_events": len(ingest.events),
                "n_parse_failures": len(ingest.failures),
                "scores": scores,
            },
        )


@dataclass(frozen=True)
class PendingRCABaselineSpec:
    """Metadata describing an unimplemented future LLM RCA baseline and its blockers."""

    baseline_id: str
    display_name: str
    description: str
    status: str
    required_modules: tuple[str, ...]


PENDING_RCA_BASELINES: dict[str, PendingRCABaselineSpec] = {
    "B1_direct_llm": PendingRCABaselineSpec(
        baseline_id="B1_direct_llm",
        display_name="Baseline B1 — Direct LLM",
        description="Raw/preprocessed incident logs passed directly to an LLM for ranked RCA.",
        status="pending_adapter",
        required_modules=(
            "src/llm/client.py",
            "src/llm/hypothesis_generation.py",
            "src/llm/schemas.py",
            "src/pipeline/incident_runner.py",
        ),
    ),
    "B2_semantic_only_llm": PendingRCABaselineSpec(
        baseline_id="B2_semantic_only_llm",
        display_name="Baseline B2 — Semantic-Only LLM",
        description="Structured events and semantic clusters without temporal/dependency graph evidence.",
        status="pending_adapter",
        required_modules=(
            "src/llm/client.py",
            "src/llm/hypothesis_generation.py",
            "src/llm/schemas.py",
            "src/retrieval/event_retriever.py",
            "src/pipeline/incident_runner.py",
        ),
    ),
    "B3_evidence_grounded_llm": PendingRCABaselineSpec(
        baseline_id="B3_evidence_grounded_llm",
        display_name="Baseline B3 — Evidence-Grounded LLM",
        description="Full evidence package + LLM hypothesis generation + verification + RCA ranking.",
        status="pending_adapter",
        required_modules=(
            "src/llm/client.py",
            "src/llm/hypothesis_generation.py",
            "src/llm/schemas.py",
            "src/retrieval/event_retriever.py",
            "src/retrieval/dependency_expansion.py",
            "src/verification/evidence_verifier.py",
            "src/rca/ranking.py",
            "src/pipeline/incident_runner.py",
        ),
    ),
}


def build_pending_rca_baseline(baseline_id: str) -> Any:
    """Explicitly refuse to instantiate unimplemented Member 4 LLM baseline adapters."""
    spec = PENDING_RCA_BASELINES.get(baseline_id)
    if spec is None:
        raise ValueError(f"unknown pending baseline: {baseline_id!r}")
    raise NotImplementedError(
        f"{spec.display_name} Member 4 adapter is pending implementation (core modules: {', '.join(spec.required_modules)})"
    )
