"""Thin evaluation adapters decoupling evaluation from pipeline internals.

Currently implemented in core repo:
- ``src.log_intelligence``: raw-line ingestion, parsing, template extraction, clustering.
- ``src.pipeline.incident_runner``: end-to-end incident triage (``run_incident_pipeline``).
- ``src.evaluation.blind_predictions``: ground-truth-blind prediction runner.

``MockTriageAdapter`` provides a deterministic offline adapter for Phase 1
contract verification. Do NOT report mock adapter outputs as real system results.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any, Iterable, Protocol

from pydantic import ValidationError

from evaluation.metrics import latency_summary_ms, rca_evaluation_metrics
from evaluation.schemas import (
    DatasetMetadata,
    EvaluationResult,
    EvaluationSummary,
    IncidentInput,
    IncidentPrediction,
    ModelConfigSnapshot,
    PredictionStatus,
    RCADatasetFixture,
)
from src.log_intelligence import IngestConfig, ingest_lines


def ensure_incident_input(case: Any) -> IncidentInput:
    """Enforce at runtime that predictors only receive label-free IncidentInput."""
    if not isinstance(case, IncidentInput):
        raise TypeError(
            f"Predictors must accept IncidentInput only, got {type(case).__name__}. "
            "Ground-truth fields must never be passed to run_case()."
        )
    return case


class TriageAdapter(Protocol):
    """Minimal contract any baseline or system adapter must satisfy."""

    def config_snapshot(self) -> ModelConfigSnapshot:
        """Return model/method configuration metadata for manifest capture."""
        ...

    def run_case(self, case: IncidentInput) -> IncidentPrediction:
        """Execute triage on a label-free IncidentInput and return an IncidentPrediction."""
        ...


class MockTriageAdapter:
    """Deterministic offline mock adapter for Phase 1 schema/harness verification.

    Uses ``src.log_intelligence.ingest_lines`` to verify real ingestion compatibility
    and ranks candidate services deterministically in input order (or by error
    frequency if parsed), without calling any external LLM.
    """

    def __init__(self, *, method_name: str = "mock_phase1_adapter", seed: int = 0) -> None:
        self._method_name = method_name
        self._seed = seed

    def config_snapshot(self) -> ModelConfigSnapshot:
        return ModelConfigSnapshot(
            method_name=self._method_name,
            provider="offline_mock",
            model_name="deterministic_mock",
            model_version="1.0",
            seed=self._seed,
            extra_params={"note": "Phase 1 contract verification mock; not an LLM or RCA baseline."},
        )

    def run_case(self, case: IncidentInput) -> IncidentPrediction:
        case = ensure_incident_input(case)
        t0 = time.perf_counter()
        ingest = ingest_lines(case.log_lines, source_name=case.case_id, config=IngestConfig())
        error_counts: dict[str, int] = {svc: 0 for svc in case.candidate_services}
        for event in ingest.events:
            if event.service in error_counts and event.severity in {"ERROR", "CRITICAL", "FATAL"}:
                error_counts[event.service] += 1

        ranked = sorted(
            case.candidate_services,
            key=lambda svc: (-error_counts[svc], case.candidate_services.index(svc)),
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return IncidentPrediction(
            case_id=case.case_id,
            status="ok",
            ranked_services=ranked,
            cited_event_ids=[ev.event_id for ev in ingest.events[:2]],
            explanation="Deterministic Phase 1 mock ranking by parsed ERROR count.",
            latency_ms=round(elapsed_ms, 4),
            raw_output={
                "n_parsed_events": len(ingest.events),
                "n_parse_failures": len(ingest.failures),
                "error_counts": error_counts,
            },
        )


def _sanitize_error_message(exc_or_msg: BaseException | str, *, max_len: int = 240) -> str:
    """Return a single-line, bounded, stack-trace-free error message for artifacts."""
    raw = str(exc_or_msg)
    cleaned = " ".join(raw.split()).strip()
    if not cleaned:
        cleaned = type(exc_or_msg).__name__ if isinstance(exc_or_msg, BaseException) else "UnknownError"
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned


def _classify_prediction_exception(exc: Exception) -> PredictionStatus:
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, (json.JSONDecodeError, ValidationError)):
        return "invalid_output"
    return "error"


# Bounded, provider-free failure text for LLM adapter runs. Provider exception text
# is never persisted for these runs: a provider error can echo request URLs, headers
# or credentials. The prediction status and error class name still classify the
# failure for metrics and dashboards.
_LLM_ERROR_MESSAGES: dict[str, str] = {
    "timeout": "LLM adapter call timed out; provider error details are withheld.",
    "invalid_output": (
        "LLM adapter returned invalid structured output; provider error details are withheld."
    ),
    "error": "LLM adapter call failed; provider error details are withheld.",
}
_DEFAULT_LLM_ERROR_MESSAGE = _LLM_ERROR_MESSAGES["error"]


def _safe_llm_error_message(status: str | None) -> str:
    """Return bounded, provider-free failure text for an LLM adapter prediction."""
    return _LLM_ERROR_MESSAGES.get(status or "", _DEFAULT_LLM_ERROR_MESSAGE)


def predict_cases(
    cases: Iterable[IncidentInput],
    adapter: TriageAdapter,
    *,
    redact_error_messages: bool = False,
) -> list[IncidentPrediction]:
    """Run label-free prediction with per-case isolation.

    ``redact_error_messages=True`` is used for LLM adapter runs. Only the status and
    the exception class name are kept; exception text is replaced with a fixed
    failure-category message, because provider errors can echo secrets. Deterministic
    runs keep the sanitized message for debugging, exactly as before.
    """
    predictions: list[IncidentPrediction] = []
    for case in cases:
        case = ensure_incident_input(case)
        t0 = time.perf_counter()
        try:
            pred = adapter.run_case(case)
        except (NotImplementedError, MemoryError):
            raise
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            failure_status = _classify_prediction_exception(exc)
            pred = IncidentPrediction(
                case_id=case.case_id,
                status=failure_status,
                ranked_services=[],
                cited_event_ids=[],
                explanation=None,
                latency_ms=round(elapsed_ms, 4),
                error_type=type(exc).__name__,
                error_message=(
                    _safe_llm_error_message(failure_status)
                    if redact_error_messages
                    else _sanitize_error_message(exc)
                ),
            )
        else:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if not isinstance(pred, IncidentPrediction):
                pred = IncidentPrediction(
                    case_id=case.case_id,
                    status="invalid_output",
                    ranked_services=[],
                    cited_event_ids=[],
                    explanation=None,
                    latency_ms=round(elapsed_ms, 4),
                    error_type="InvalidPredictionType",
                    error_message=f"Adapter returned {type(pred).__name__} instead of IncidentPrediction.",
                )
            elif pred.case_id != case.case_id:
                pred = IncidentPrediction(
                    case_id=case.case_id,
                    status="invalid_output",
                    ranked_services=[],
                    cited_event_ids=[],
                    explanation=None,
                    latency_ms=pred.latency_ms,
                    error_type="CaseIdMismatch",
                    error_message=(
                        f"Adapter returned prediction for case_id={pred.case_id!r}, "
                        f"expected {case.case_id!r}."
                    ),
                )
            elif redact_error_messages and pred.error_message is not None:
                # An adapter may copy provider text into its own prediction record.
                pred = pred.model_copy(
                    update={"error_message": _safe_llm_error_message(pred.status)}
                )

        predictions.append(pred)
    return predictions


def build_evaluation_result(
    predictions: list[IncidentPrediction],
    dataset: DatasetMetadata,
    model_config: ModelConfigSnapshot,
    rca_metrics: dict[str, Any],
    *,
    run_id: str,
) -> EvaluationResult:
    """Serialize the scores computed by the evaluator, shared by both entry points."""
    summary = EvaluationSummary(
        n_incidents=rca_metrics["n_incidents"],
        n_succeeded=rca_metrics["n_succeeded"],
        n_failed=rca_metrics["n_failed"],
        n_scored=rca_metrics["n_scored"],
        n_scoring_failed=rca_metrics["n_scoring_failed"],
        prediction_success_rate=rca_metrics["prediction_success_rate"],
        prediction_failure_rate=rca_metrics["prediction_failure_rate"],
        structured_output_failure_rate=rca_metrics["invalid_prediction_rate"],
        top_1_accuracy=rca_metrics["top_1_accuracy"],
        top_3_accuracy=rca_metrics["top_k_accuracy"]["3"],
        mean_reciprocal_rank=rca_metrics["mean_reciprocal_rank"],
        latency_ms=latency_summary_ms([prediction.latency_ms for prediction in predictions]),
    )

    notes = []
    if dataset.is_synthetic:
        notes.append("SYNTHETIC FIXTURE ONLY: Do not report these metrics as real-world RCA evidence.")

    return EvaluationResult(
        run_id=run_id,
        created_at_utc=datetime.now(timezone.utc).isoformat(),
        n_repeats=1,
        dataset=dataset,
        model_config_snapshot=model_config,
        summary=summary,
        predictions=predictions,
        notes=notes,
    )


def evaluate_fixture_with_adapter(
    fixture: RCADatasetFixture,
    adapter: TriageAdapter,
    *,
    run_id: str,
    dataset_sha256: str | None = None,
    redact_error_messages: bool = False,
) -> EvaluationResult:
    """Evaluate an already-loaded fixture in memory for tests and local callers."""
    predictions = predict_cases(
        (case.to_input() for case in fixture.cases), adapter,
        redact_error_messages=redact_error_messages,
    )
    metrics = rca_evaluation_metrics(predictions, [case.to_ground_truth() for case in fixture.cases])
    split = fixture.cases[0].split if len({case.split for case in fixture.cases}) == 1 else "smoke"
    return build_evaluation_result(
        predictions,
        DatasetMetadata(
            dataset_name=fixture.dataset_name,
            dataset_version=fixture.dataset_version,
            source=fixture.source,
            split=split,
            is_synthetic=fixture.is_synthetic,
            n_cases=metrics["n_incidents"],
            dataset_sha256=dataset_sha256,
        ),
        adapter.config_snapshot(),
        metrics,
        run_id=run_id,
    )
