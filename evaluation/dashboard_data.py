"""Artifact-driven discovery, validation, and normalization for the evaluation dashboard.

All values are loaded dynamically from saved Phase 1–4 artifacts under a
configured ``artifact_root``. Missing values remain ``None`` (never coerced to
zero), corrupted directories are surfaced explicitly without crashing the
dashboard, and SHA-256 verification reuses ``verify_experiment_dir`` and
``verify_run_dir``.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from evaluation.capabilities import inspect_capabilities
from experiments.rca_experiment_runner import (
    SUPPORTED_ABLATIONS,
    SUPPORTED_CLUSTERING_BASELINES,
    SUPPORTED_RCA_BASELINES,
    verify_experiment_dir,
)
from experiments.verify_run_artifacts import _safe_artifact_path, _verify_hash_map, verify_run_dir
from src.evaluation.prediction_artifacts import sha256_file

SUPPORTED_EXPERIMENT_MANIFEST_VERSIONS = {"1.0.0"}


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _read_json_safe(path: Path, root: Path) -> tuple[Any | None, str | None]:
    if not _is_within(path, root):
        return None, f"Path escapes artifact root: {path}"
    if not path.is_file():
        return None, f"Missing file: {path.name}"
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"Invalid JSON in {path.name}: {exc}"


def _classify_dataset_type(is_synthetic: bool | None) -> str:
    if is_synthetic is True:
        return "synthetic"
    if is_synthetic is False:
        return "real"
    return "unknown"


@dataclass(frozen=True)
class ExperimentRecord:
    """Normalized view of a discovered experiment or pipeline run."""

    experiment_id: str
    experiment_name: str
    run_kind: str
    status: str
    target_name: str
    started_at_utc: str | None
    finished_at_utc: str | None
    dataset_name: str | None
    dataset_type: str
    is_synthetic: bool | None
    schema_version: str | None
    artifact_dir: str
    metrics: dict[str, Any]
    ablation_diff: dict[str, Any] | None
    verification: dict[str, Any] | None
    error_message: str | None
    raw_manifest: dict[str, Any] | None
    case_outcomes: list[dict[str, Any]] = field(default_factory=list)
    case_load_warning: str | None = None


@dataclass(frozen=True)
class RobustnessBundle:
    """Normalized Phase 4 robustness evaluation bundle."""

    bundle_id: str
    artifact_dir: str
    is_synthetic: bool | None
    n_scenarios: int
    n_passed: int
    n_failed: int
    n_error: int
    n_skipped: int
    success_rate: float | None
    scenarios: list[dict[str, Any]]
    verification: dict[str, Any] | None
    error_message: str | None


@dataclass(frozen=True)
class PerformanceBundle:
    """Normalized Phase 4 performance, scale, and sensitivity bundle."""

    bundle_id: str
    artifact_dir: str
    is_synthetic: bool | None
    repeated_benchmark: dict[str, Any] | None
    scale_benchmark: list[dict[str, Any]]
    seed_sensitivity: list[dict[str, Any]]
    config_sensitivity: list[dict[str, Any]]
    llm_telemetry_status: str | None
    verification: dict[str, Any] | None
    error_message: str | None


@dataclass(frozen=True)
class LLMStatusInfo:
    """Live inspection of Member 3 core APIs and Member 4 LLM adapter readiness."""

    llm_available: bool
    missing_modules: list[str]
    blocked_baselines: list[dict[str, Any]]
    core_components_exist: bool = False
    adapters_implemented: bool = False
    core_components: dict[str, dict[str, Any]] = field(default_factory=dict)
    capabilities: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class FrozenBundle:
    """A prediction or independent score bundle and its local verification result."""

    kind: str
    artifact_dir: str
    payload: dict[str, Any] | None = None
    n_hashes: int = 0
    error: str | None = None
    source_prediction: str | None = None
    manifest: dict[str, Any] = field(default_factory=dict)
    manifest_sha256: str | None = None


@dataclass(frozen=True)
class DashboardSnapshot:
    """Complete artifact-driven state for the evaluation dashboard."""

    artifact_root: str
    experiments: list[ExperimentRecord] = field(default_factory=list)
    robustness_bundles: list[RobustnessBundle] = field(default_factory=list)
    performance_bundles: list[PerformanceBundle] = field(default_factory=list)
    llm_status: LLMStatusInfo | None = None
    registered_rca_baselines: dict[str, str] = field(default_factory=dict)
    registered_clustering_baselines: dict[str, str] = field(default_factory=dict)
    registered_ablations: dict[str, dict[str, Any]] = field(default_factory=dict)
    dataset_classification: str = "none"
    warnings: list[str] = field(default_factory=list)
    frozen_bundles: list[FrozenBundle] = field(default_factory=list)


def inspect_llm_availability(repo_root: str | Path) -> LLMStatusInfo:
    """Inspect Member 3 public APIs and Member 4 LLM adapter/benchmark readiness."""
    root = Path(repo_root).resolve()
    report = inspect_capabilities(root)

    baseline_rows: list[dict[str, Any]] = []
    for cap in report.capabilities:
        if cap.kind != "baseline":
            continue
        baseline_rows.append(
            {
                "baseline_id": cap.capability_id,
                "display_name": cap.display_name,
                "status": cap.status,
                "core_components_exist": cap.core_components_exist,
                "adapter_exists": cap.adapter_exists,
                "smoke_tested": cap.smoke_tested,
                "benchmark_evaluated": cap.benchmark_evaluated,
                "required_modules": list(cap.required_modules),
                "missing_components": list(cap.missing_components),
            }
        )

    return LLMStatusInfo(
        llm_available=report.llm_available,
        missing_modules=[
            report.core_components[comp].module_path for comp in report.missing_components
        ],
        blocked_baselines=baseline_rows,
        core_components_exist=report.core_components_exist,
        adapters_implemented=report.adapters_implemented,
        core_components={k: v.to_dict() for k, v in report.core_components.items()},
        capabilities=[cap.to_dict() for cap in report.capabilities],
    )


def _safe_verify_experiment(exp_dir: Path) -> dict[str, Any]:
    try:
        return verify_experiment_dir(exp_dir)
    except Exception as exc:
        return {"ok": False, "n_hashes_checked": 0, "n_hashes_ok": 0, "n_hash_failures": 0, "error": str(exc), "checks": []}


def _safe_verify_run(run_dir: Path) -> dict[str, Any]:
    try:
        return verify_run_dir(run_dir)
    except Exception as exc:
        return {"ok": False, "n_hashes_checked": 0, "n_hashes_ok": 0, "n_hash_failures": 0, "error": str(exc), "checks": []}


def _normalize_rca_metrics(raw_rca: dict[str, Any]) -> dict[str, Any]:
    """Normalize RCA metrics for both Phase 3+ and older artifacts without fabricating missing fields."""
    rca = dict(raw_rca)
    n_incidents = rca.get("n_incidents")
    n_succeeded = rca.get("n_succeeded")
    n_failed = rca.get("n_failed")

    if (
        rca.get("prediction_success_rate") is None
        and isinstance(n_incidents, int)
        and n_incidents > 0
        and isinstance(n_succeeded, int)
    ):
        rca["prediction_success_rate"] = n_succeeded / n_incidents

    if rca.get("prediction_failure_rate") is None:
        if rca.get("failed_prediction_rate") is not None:
            rca["prediction_failure_rate"] = rca["failed_prediction_rate"]
        elif isinstance(n_incidents, int) and n_incidents > 0 and isinstance(n_failed, int):
            rca["prediction_failure_rate"] = n_failed / n_incidents

    return rca


def _sanitize_dashboard_error(msg: Any, *, max_len: int = 200) -> str | None:
    if msg is None:
        return None
    cleaned = " ".join(str(msg).split()).strip()
    if not cleaned:
        return None
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned


def _load_case_outcomes(
    exp_dir: Path,
    root: Path,
    eval_summary: dict[str, Any] | None,
    rca_metrics: dict[str, Any],
) -> tuple[list[dict[str, Any]], str | None]:
    """Load per-case prediction outcomes and scoring status safely from artifacts."""
    missing_gt_ids = set(rca_metrics.get("missing_ground_truth_case_ids") or [])
    has_scoring_info = "n_scored" in rca_metrics

    def _scoring_status(case_id: str, pred_status: str) -> str:
        if case_id in missing_gt_ids:
            return "missing_ground_truth"
        if pred_status == "corrupted":
            return "not_scored"
        if has_scoring_info:
            return "scored"
        return "unknown"

    preds_jsonl = exp_dir / "predictions.jsonl"
    if preds_jsonl.is_file():
        if not _is_within(preds_jsonl, root):
            return [], f"Path escapes artifact root: {preds_jsonl}"
        try:
            raw_lines = preds_jsonl.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            return [], f"Failed to read predictions.jsonl: {exc}"

        non_empty = [line for line in raw_lines if line.strip()]
        if non_empty:
            outcomes: list[dict[str, Any]] = []
            malformed_count = 0
            for idx, line in enumerate(non_empty, start=1):
                try:
                    item = json.loads(line)
                except json.JSONDecodeError as exc:
                    malformed_count += 1
                    outcomes.append({
                        "case_id": f"<malformed_line_{idx}>",
                        "status": "corrupted",
                        "top_1_service": None,
                        "ranked_services": [],
                        "error_type": "MalformedPredictionJSON",
                        "error_message": _sanitize_dashboard_error(exc.msg),
                        "scoring_status": "not_scored",
                        "latency_ms": None,
                    })
                    continue
                if not isinstance(item, dict):
                    malformed_count += 1
                    outcomes.append({
                        "case_id": f"<malformed_line_{idx}>",
                        "status": "corrupted",
                        "top_1_service": None,
                        "ranked_services": [],
                        "error_type": "MalformedPredictionRecord",
                        "error_message": "Prediction record must be a JSON object",
                        "scoring_status": "not_scored",
                        "latency_ms": None,
                    })
                    continue
                case_id = str(item.get("case_id") or f"<missing_case_id_{idx}>")
                status = str(item.get("status") or "unknown")
                ranked = item.get("ranked_services") if isinstance(item.get("ranked_services"), list) else []
                outcomes.append({
                    "case_id": case_id,
                    "status": status,
                    "top_1_service": ranked[0] if ranked else None,
                    "ranked_services": ranked,
                    "error_type": item.get("error_type"),
                    "error_message": _sanitize_dashboard_error(item.get("error_message")),
                    "scoring_status": _scoring_status(case_id, status),
                    "latency_ms": item.get("latency_ms"),
                })
            warning = (
                f"{malformed_count} malformed record(s) in predictions.jsonl"
                if malformed_count
                else None
            )
            return outcomes, warning

    eval_json, eval_err = _read_json_safe(exp_dir / "evaluation.json", root)
    if isinstance(eval_json, dict) and isinstance(eval_json.get("predictions"), list):
        outcomes = []
        for idx, item in enumerate(eval_json["predictions"], start=1):
            if not isinstance(item, dict):
                continue
            case_id = str(item.get("case_id") or f"<missing_case_id_{idx}>")
            status = str(item.get("status") or "unknown")
            ranked = item.get("ranked_services") if isinstance(item.get("ranked_services"), list) else []
            outcomes.append({
                "case_id": case_id,
                "status": status,
                "top_1_service": ranked[0] if ranked else None,
                "ranked_services": ranked,
                "error_type": item.get("error_type"),
                "error_message": _sanitize_dashboard_error(item.get("error_message")),
                "scoring_status": _scoring_status(case_id, status),
                "latency_ms": item.get("latency_ms"),
            })
        return outcomes, None
    if eval_err and (exp_dir / "evaluation.json").is_file():
        return [], eval_err

    if isinstance(eval_summary, dict) and isinstance(eval_summary.get("case_statuses"), list):
        outcomes = []
        for item in eval_summary["case_statuses"]:
            if not isinstance(item, dict):
                continue
            case_id = str(item.get("case_id") or "unknown")
            status = str(item.get("status") or "unknown")
            outcomes.append({
                "case_id": case_id,
                "status": status,
                "top_1_service": None,
                "ranked_services": [],
                "error_type": item.get("error_type"),
                "error_message": None,
                "scoring_status": _scoring_status(case_id, status),
                "latency_ms": None,
            })
        return outcomes, None

    if preds_jsonl.is_file():
        return [], "predictions.jsonl is empty"
    return [], None


def _parse_phase3_or_phase4_experiment(exp_dir: Path, root: Path) -> ExperimentRecord:
    manifest_data, err = _read_json_safe(exp_dir / "manifest.json", root)
    verification = _safe_verify_experiment(exp_dir)

    if err or not isinstance(manifest_data, dict):
        return ExperimentRecord(
            experiment_id=exp_dir.name,
            experiment_name=exp_dir.name,
            run_kind="corrupted",
            status="corrupted",
            target_name="unknown",
            started_at_utc=None,
            finished_at_utc=None,
            dataset_name=None,
            dataset_type="unknown",
            is_synthetic=None,
            schema_version=None,
            artifact_dir=str(exp_dir),
            metrics={},
            ablation_diff=None,
            verification=verification,
            error_message=err or "manifest.json must be a JSON object",
            raw_manifest=None,
        )

    schema_ver = manifest_data.get("manifest_schema_version")
    if schema_ver not in SUPPORTED_EXPERIMENT_MANIFEST_VERSIONS:
        return ExperimentRecord(
            experiment_id=str(manifest_data.get("experiment_id") or exp_dir.name),
            experiment_name=str(manifest_data.get("experiment_name") or exp_dir.name),
            run_kind=str(manifest_data.get("run_kind") or "unknown"),
            status="corrupted",
            target_name="unknown",
            started_at_utc=manifest_data.get("started_at_utc"),
            finished_at_utc=manifest_data.get("finished_at_utc"),
            dataset_name=None,
            dataset_type="unknown",
            is_synthetic=None,
            schema_version=str(schema_ver) if schema_ver is not None else None,
            artifact_dir=str(exp_dir),
            metrics={},
            ablation_diff=None,
            verification=verification,
            error_message=f"Unsupported manifest_schema_version: {schema_ver!r}",
            raw_manifest=manifest_data,
        )

    dataset = manifest_data.get("dataset") if isinstance(manifest_data.get("dataset"), dict) else {}
    is_synth = dataset.get("is_synthetic") if isinstance(dataset.get("is_synthetic"), bool) else None
    dataset_name = dataset.get("dataset_name") or (
        Path(str(dataset.get("dataset_path"))).name if dataset.get("dataset_path") else None
    )

    boa = manifest_data.get("baseline_or_ablation")
    boa_dict = boa if isinstance(boa, dict) else {}
    target_name = str(boa_dict.get("name") or "unknown")
    ablation_diff = boa_dict.get("ablation") if isinstance(boa_dict.get("ablation"), dict) else (
        {
            "family": boa_dict.get("family"),
            "changed_parameter": boa_dict.get("changed_parameter"),
            "default_value": boa_dict.get("default_value"),
            "ablated_value": boa_dict.get("ablated_value"),
        }
        if "changed_parameter" in boa_dict
        else None
    )

    eval_summary = manifest_data.get("evaluation_summary")
    if not isinstance(eval_summary, dict) and (exp_dir / "summary.json").is_file():
        fallback_summary, _ = _read_json_safe(exp_dir / "summary.json", root)
        if isinstance(fallback_summary, dict):
            eval_summary = fallback_summary

    metrics: dict[str, Any] = {}
    if isinstance(eval_summary, dict):
        if isinstance(eval_summary.get("rca_metrics"), dict):
            metrics["rca_metrics"] = _normalize_rca_metrics(eval_summary["rca_metrics"])
        if isinstance(eval_summary.get("efficiency_metrics"), dict):
            metrics["efficiency_metrics"] = eval_summary["efficiency_metrics"]
        for k in ("n_events", "n_failures", "n_unique_templates", "n_clusters", "wall_time_ms", "skipped"):
            if k in eval_summary:
                metrics[k] = eval_summary[k]

    case_outcomes, case_load_warning = _load_case_outcomes(
        exp_dir,
        root,
        eval_summary if isinstance(eval_summary, dict) else None,
        metrics.get("rca_metrics", {}),
    )

    err_obj = manifest_data.get("error")
    err_msg = None
    if isinstance(err_obj, dict):
        err_msg = f"{err_obj.get('type', 'Error')}: {err_obj.get('message', '')}"
    elif isinstance(err_obj, str):
        err_msg = err_obj

    return ExperimentRecord(
        experiment_id=str(manifest_data.get("experiment_id") or exp_dir.name),
        experiment_name=str(manifest_data.get("experiment_name") or exp_dir.name),
        run_kind=str(manifest_data.get("run_kind") or "unknown"),
        status=str(manifest_data.get("status") or "incomplete"),
        target_name=target_name,
        started_at_utc=manifest_data.get("started_at_utc"),
        finished_at_utc=manifest_data.get("finished_at_utc"),
        dataset_name=str(dataset_name) if dataset_name else None,
        dataset_type=_classify_dataset_type(is_synth),
        is_synthetic=is_synth,
        schema_version=str(schema_ver),
        artifact_dir=str(exp_dir),
        metrics=metrics,
        ablation_diff=ablation_diff,
        verification=verification,
        error_message=err_msg,
        raw_manifest=manifest_data,
        case_outcomes=case_outcomes,
        case_load_warning=case_load_warning,
    )


def _parse_review1_pipeline_run(run_dir: Path, root: Path) -> ExperimentRecord:
    exp_manifest, err = _read_json_safe(run_dir / "experiment_manifest.json", root)
    verification = _safe_verify_run(run_dir)
    if err or not isinstance(exp_manifest, dict):
        return ExperimentRecord(
            experiment_id=run_dir.name,
            experiment_name=run_dir.name,
            run_kind="corrupted",
            status="corrupted",
            target_name="log_pipeline",
            started_at_utc=None,
            finished_at_utc=None,
            dataset_name=None,
            dataset_type="unknown",
            is_synthetic=None,
            schema_version=None,
            artifact_dir=str(run_dir),
            metrics={},
            ablation_diff=None,
            verification=verification,
            error_message=err or "Invalid experiment_manifest.json",
            raw_manifest=None,
        )

    dataset = exp_manifest.get("dataset") if isinstance(exp_manifest.get("dataset"), dict) else {}
    ds_name = str(dataset.get("name") or run_dir.name)
    is_synth = "synthetic" in ds_name.lower() or "synthetic" in str(dataset.get("source_url", "")).lower()
    pipe_manifest = exp_manifest.get("pipeline_manifest") if isinstance(exp_manifest.get("pipeline_manifest"), dict) else {}
    ingest = pipe_manifest.get("ingest") if isinstance(pipe_manifest.get("ingest"), dict) else {}
    runtime = exp_manifest.get("runtime") if isinstance(exp_manifest.get("runtime"), dict) else {}
    metrics = {
        "n_events": ingest.get("n_events"),
        "n_failures": ingest.get("n_failures"),
        "n_unique_templates": pipe_manifest.get("n_unique_templates"),
        "n_clusters": pipe_manifest.get("n_clusters"),
        "wall_time_ms": runtime.get("pipeline_wall_time_ms"),
    }
    evaluation = exp_manifest.get("evaluation")
    if isinstance(evaluation, dict):
        metrics["clustering_evaluation"] = evaluation

    return ExperimentRecord(
        experiment_id=run_dir.name,
        experiment_name=run_dir.name,
        run_kind="pipeline",
        status="completed" if exp_manifest.get("experiment_status") == "completed_pipeline_run" else "incomplete",
        target_name="log_intelligence_pipeline",
        started_at_utc=exp_manifest.get("created_at_utc"),
        finished_at_utc=exp_manifest.get("created_at_utc"),
        dataset_name=ds_name,
        dataset_type=_classify_dataset_type(True if is_synth else None),
        is_synthetic=True if is_synth else None,
        schema_version=str(exp_manifest.get("schema_version")),
        artifact_dir=str(run_dir),
        metrics=metrics,
        ablation_diff=None,
        verification=verification,
        error_message=None,
        raw_manifest=exp_manifest,
    )


def _parse_robustness_bundle(bundle_dir: Path, root: Path) -> RobustnessBundle | None:
    rob_path = bundle_dir / "robustness_results.json"
    if not rob_path.is_file():
        return None
    data, err = _read_json_safe(rob_path, root)
    verification = _safe_verify_experiment(bundle_dir)
    if err or not isinstance(data, dict):
        return RobustnessBundle(
            bundle_id=bundle_dir.name,
            artifact_dir=str(bundle_dir),
            is_synthetic=None,
            n_scenarios=0,
            n_passed=0,
            n_failed=0,
            n_error=0,
            n_skipped=0,
            success_rate=None,
            scenarios=[],
            verification=verification,
            error_message=err or "robustness_results.json must be a JSON object",
        )
    scenarios = data.get("scenarios") if isinstance(data.get("scenarios"), list) else []
    n_total = int(data.get("n_scenarios", len(scenarios)))
    n_passed = int(data.get("n_passed", 0))
    return RobustnessBundle(
        bundle_id=bundle_dir.name,
        artifact_dir=str(bundle_dir),
        is_synthetic=data.get("is_synthetic") if isinstance(data.get("is_synthetic"), bool) else None,
        n_scenarios=n_total,
        n_passed=n_passed,
        n_failed=int(data.get("n_failed", 0)),
        n_error=int(data.get("n_error", 0)),
        n_skipped=int(data.get("n_skipped", 0)),
        success_rate=(n_passed / n_total) if n_total > 0 else None,
        scenarios=[s for s in scenarios if isinstance(s, dict)],
        verification=verification,
        error_message=None,
    )


def _parse_performance_bundle(bundle_dir: Path, root: Path) -> PerformanceBundle | None:
    perf_path = bundle_dir / "performance_results.json"
    if not perf_path.is_file():
        return None
    data, err = _read_json_safe(perf_path, root)
    verification = _safe_verify_experiment(bundle_dir)
    if err or not isinstance(data, dict):
        return PerformanceBundle(
            bundle_id=bundle_dir.name,
            artifact_dir=str(bundle_dir),
            is_synthetic=None,
            repeated_benchmark=None,
            scale_benchmark=[],
            seed_sensitivity=[],
            config_sensitivity=[],
            llm_telemetry_status=None,
            verification=verification,
            error_message=err or "performance_results.json must be a JSON object",
        )
    sens = data.get("seed_and_config_sensitivity")
    sens_dict = sens if isinstance(sens, dict) else {}
    return PerformanceBundle(
        bundle_id=bundle_dir.name,
        artifact_dir=str(bundle_dir),
        is_synthetic=data.get("is_synthetic") if isinstance(data.get("is_synthetic"), bool) else None,
        repeated_benchmark=data.get("repeated_benchmark_synthetic_10_lines")
        if isinstance(data.get("repeated_benchmark_synthetic_10_lines"), dict)
        else None,
        scale_benchmark=[r for r in data.get("scale_benchmark", []) if isinstance(r, dict)],
        seed_sensitivity=[r for r in sens_dict.get("seed_sensitivity", []) if isinstance(r, dict)],
        config_sensitivity=[r for r in sens_dict.get("config_sensitivity", []) if isinstance(r, dict)],
        llm_telemetry_status=data.get("llm_telemetry_status"),
        verification=verification,
        error_message=None,
    )


def _read_frozen_bundle(manifest_path: Path, root: Path, *, kind: str) -> FrozenBundle:
    directory = manifest_path.parent
    bundle = FrozenBundle(kind=kind, artifact_dir=str(directory))
    manifest, error = _read_json_safe(manifest_path, root)
    if error or not isinstance(manifest, dict):
        return replace(bundle, error=error or "Invalid bundle manifest")
    try:
        _safe_artifact_path(directory, manifest_path.name)
        payload_name = (
            manifest.get("prediction_file", "predictions.json")
            if kind == "prediction" else "service_evaluation_summary.json"
        )
        path = _safe_artifact_path(directory, payload_name)
        hashes = manifest.get("artifact_sha256")
        if not isinstance(hashes, dict) or payload_name not in hashes:
            raise ValueError("Bundle manifest does not cover its payload")
        checks = _verify_hash_map(directory, hashes, manifest_path.name)
        failed = [check["artifact"] for check in checks if check["status"] != "ok"]
        if failed:
            raise ValueError(f"Checksum verification failed for {', '.join(failed)}")
        payload, error = _read_json_safe(path, root)
        if error or not isinstance(payload, dict) or payload.get("schema_version") != 1:
            raise ValueError(error or "Invalid or unsupported bundle payload")
        if kind == "prediction" and (
            payload.get("prediction_mode") != "ground_truth_blind" or not isinstance(payload.get("cases"), list)
        ):
            raise ValueError("Invalid frozen prediction bundle")
        return replace(
            bundle, payload=payload, n_hashes=len(checks), manifest=manifest,
            manifest_sha256=sha256_file(manifest_path),
        )
    except (OSError, ValueError) as exc:
        return replace(bundle, error=str(exc))


def _discover_frozen_bundles(root: Path) -> list[FrozenBundle]:
    predictions = [
        _read_frozen_bundle(path, root, kind="prediction")
        for path in sorted(root.rglob("prediction_manifest.json"))
        if not (path.parent / "manifest.json").is_file()
    ]
    by_digest = {bundle.manifest_sha256: bundle for bundle in predictions if bundle.manifest_sha256}
    scores = []
    for path in sorted(root.rglob("service_evaluation_manifest.json")):
        score = _read_frozen_bundle(path, root, kind="score")
        source_digest = score.manifest.get("prediction_manifest_sha256")
        prediction = by_digest.get(source_digest) if isinstance(source_digest, str) else None
        if prediction is not None:
            filename = prediction.manifest.get("prediction_file", "predictions.json")
            if prediction.manifest["artifact_sha256"][filename] == score.manifest.get("prediction_file_sha256"):
                score = replace(score, source_prediction=prediction.artifact_dir)
            else:
                score = replace(score, payload=None, error="Scoring manifest disagrees with the source prediction digest")
        scores.append(score)
    return predictions + scores


def load_dashboard_snapshot(
    artifact_root: str | Path = Path("artifacts"),
    *,
    repo_root: str | Path | None = None,
) -> DashboardSnapshot:
    """Discover and normalize all available evaluation artifacts safely."""
    resolved_repo = Path(repo_root).resolve() if repo_root else Path(__file__).resolve().parents[1]
    root = Path(artifact_root).resolve()
    llm_info = inspect_llm_availability(resolved_repo)
    ablations_meta = {
        k: {
            "family": v.family,
            "changed_parameter": v.changed_parameter,
            "default_value": v.default_value,
            "ablated_value": v.ablated_value,
            "description": v.description,
        }
        for k, v in SUPPORTED_ABLATIONS.items()
    }

    if not root.is_dir():
        return DashboardSnapshot(
            artifact_root=str(root),
            llm_status=llm_info,
            registered_rca_baselines=dict(SUPPORTED_RCA_BASELINES),
            registered_clustering_baselines=dict(SUPPORTED_CLUSTERING_BASELINES),
            registered_ablations=ablations_meta,
            dataset_classification="none",
            warnings=[f"Artifact root does not exist: {root}"],
        )

    experiments: list[ExperimentRecord] = []
    robustness_bundles: list[RobustnessBundle] = []
    performance_bundles: list[PerformanceBundle] = []
    warnings: list[str] = []

    candidate_dirs: list[Path] = []
    for sub in sorted(root.iterdir()):
        if not sub.is_dir():
            continue
        if sub.name in {"experiments", "phase4"}:
            for nested in sorted(sub.iterdir()):
                if nested.is_dir():
                    candidate_dirs.append(nested)
        else:
            candidate_dirs.append(sub)

    for cand in candidate_dirs:
        if not _is_within(cand, root):
            warnings.append(f"Skipped directory outside artifact root: {cand}")
            continue
        has_manifest = (cand / "manifest.json").is_file()
        has_exp_manifest = (cand / "experiment_manifest.json").is_file()
        has_rob = (cand / "robustness_results.json").is_file()
        has_perf = (cand / "performance_results.json").is_file()

        if has_manifest:
            experiments.append(_parse_phase3_or_phase4_experiment(cand, root))
        elif has_exp_manifest:
            experiments.append(_parse_review1_pipeline_run(cand, root))
        elif (cand / "config.json").is_file() or (cand / "summary.json").is_file():
            experiments.append(
                ExperimentRecord(
                    experiment_id=cand.name,
                    experiment_name=cand.name,
                    run_kind="incomplete",
                    status="incomplete",
                    target_name="unknown",
                    started_at_utc=None,
                    finished_at_utc=None,
                    dataset_name=None,
                    dataset_type="unknown",
                    is_synthetic=None,
                    schema_version=None,
                    artifact_dir=str(cand),
                    metrics={},
                    ablation_diff=None,
                    verification=_safe_verify_experiment(cand),
                    error_message="Incomplete experiment directory (missing manifest.json).",
                    raw_manifest=None,
                )
            )

        if has_rob:
            rob = _parse_robustness_bundle(cand, root)
            if rob is not None:
                robustness_bundles.append(rob)
        if has_perf:
            perf = _parse_performance_bundle(cand, root)
            if perf is not None:
                performance_bundles.append(perf)

    frozen_bundles = _discover_frozen_bundles(root)
    types_seen = {e.dataset_type for e in experiments} - {"unknown"}
    for bundle in frozen_bundles:
        payload = bundle.payload or {}
        dataset = payload.get("experiment") if bundle.kind == "prediction" else payload.get("dataset")
        if isinstance(dataset, dict) and isinstance(dataset.get("is_synthetic"), bool):
            types_seen.add(_classify_dataset_type(dataset["is_synthetic"]))
    if not experiments and not robustness_bundles and not performance_bundles and not frozen_bundles:
        ds_class = "none"
    elif types_seen == {"synthetic"}:
        ds_class = "synthetic"
    elif types_seen == {"real"}:
        ds_class = "real"
    elif len(types_seen) > 1:
        ds_class = "mixed"
    else:
        ds_class = "synthetic" if any(
            b.is_synthetic for b in robustness_bundles
        ) or any(b.is_synthetic for b in performance_bundles) else "unknown"

    return DashboardSnapshot(
        artifact_root=str(root),
        experiments=experiments,
        robustness_bundles=robustness_bundles,
        performance_bundles=performance_bundles,
        llm_status=llm_info,
        registered_rca_baselines=dict(SUPPORTED_RCA_BASELINES),
        registered_clustering_baselines=dict(SUPPORTED_CLUSTERING_BASELINES),
        registered_ablations=ablations_meta,
        dataset_classification=ds_class,
        warnings=warnings,
        frozen_bundles=frozen_bundles,
    )


def filter_experiments(
    experiments: list[ExperimentRecord],
    *,
    status: str | None = None,
    run_kind: str | None = None,
    target_name: str | None = None,
    dataset_type: str | None = None,
    search_id: str | None = None,
) -> list[ExperimentRecord]:
    """Filter discovered experiments by status, kind, target, dataset type, or ID."""
    out = experiments
    if status and status != "all":
        out = [e for e in out if e.status == status]
    if run_kind and run_kind != "all":
        out = [e for e in out if e.run_kind == run_kind]
    if target_name and target_name != "all":
        out = [e for e in out if e.target_name == target_name]
    if dataset_type and dataset_type != "all":
        out = [e for e in out if e.dataset_type == dataset_type]
    if search_id:
        q = search_id.strip().lower()
        out = [e for e in out if q in e.experiment_id.lower() or q in e.experiment_name.lower()]
    return out


def compute_overview_counts(snapshot: DashboardSnapshot) -> dict[str, Any]:
    """Aggregate overview counts without dropping failed or corrupted experiments."""
    exps = snapshot.experiments
    verified_ok = sum(1 for e in exps if e.verification and e.verification.get("ok") is True)
    verified_failed = sum(1 for e in exps if e.verification and e.verification.get("ok") is False)

    rca_list = [
        e.metrics["rca_metrics"]
        for e in exps
        if isinstance(e.metrics.get("rca_metrics"), dict)
    ]
    total_eval_cases = sum(r["n_incidents"] for r in rca_list if isinstance(r.get("n_incidents"), int))
    total_succeeded = sum(r["n_succeeded"] for r in rca_list if isinstance(r.get("n_succeeded"), int))
    total_failed = sum(r["n_failed"] for r in rca_list if isinstance(r.get("n_failed"), int))

    scored_vals = [r["n_scored"] for r in rca_list if isinstance(r.get("n_scored"), int)]
    scoring_fail_vals = [r["n_scoring_failed"] for r in rca_list if isinstance(r.get("n_scoring_failed"), int)]

    return {
        "total_experiments": len(exps),
        "completed": sum(1 for e in exps if e.status == "completed"),
        "partial_failure": sum(1 for e in exps if e.status == "partial_failure"),
        "failed": sum(1 for e in exps if e.status == "failed"),
        "corrupted_or_incomplete": sum(1 for e in exps if e.status in {"corrupted", "incomplete"}),
        "verified_ok": verified_ok,
        "verified_failed": verified_failed,
        "dataset_classification": snapshot.dataset_classification,
        "total_eval_cases": total_eval_cases if rca_list else None,
        "total_predictions_succeeded": total_succeeded if rca_list else None,
        "total_predictions_failed": total_failed if rca_list else None,
        "total_cases_scored": sum(scored_vals) if scored_vals else None,
        "total_scoring_failures": sum(scoring_fail_vals) if scoring_fail_vals else None,
        "overall_prediction_success_rate": (
            (total_succeeded / total_eval_cases) if (rca_list and total_eval_cases > 0) else None
        ),
        "overall_prediction_failure_rate": (
            (total_failed / total_eval_cases) if (rca_list and total_eval_cases > 0) else None
        ),
    }
