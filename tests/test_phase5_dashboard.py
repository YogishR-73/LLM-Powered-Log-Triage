"""Phase 5 tests: artifact discovery, validation, normalization, filtering, integrity, and UI smoke."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from evaluation.dashboard_data import (
    compute_overview_counts,
    filter_experiments,
    inspect_llm_availability,
    load_dashboard_snapshot,
)
from evaluation.pipeline_adapter import MockTriageAdapter
from evaluation.schemas import IncidentInput, IncidentPrediction, ModelConfigSnapshot
from experiments.rca_experiment_runner import ExperimentConfig, run_rca_experiment
from src.evaluation.prediction_artifacts import sha256_file, write_json
from src.evaluation.service_scoring import score_frozen_predictions

REPO_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_RCA_FIXTURE = REPO_ROOT / "data" / "synthetic_rca_fixture.json"


def test_dashboard_discovers_verifies_and_displays_member3_frozen_bundles(tmp_path: Path, monkeypatch) -> None:
    prediction_path = tmp_path / "pilot" / "predictions" / "predictions.json"
    score_dir = tmp_path / "pilot" / "independent_scores"
    labels_path = tmp_path / "labels.json"
    write_json(prediction_path, {
        "schema_version": 1,
        "prediction_mode": "ground_truth_blind",
        "experiment": {
            "experiment_id": "offline_pilot", "dataset_name": "synthetic fixture",
            "dataset_version": "fixture-1", "dataset_split": "test", "is_synthetic": True,
        },
        "n_cases_total": 2,
        "n_cases_successful": 2,
        "n_cases_failed": 0,
        "n_cases_abstained": 1,
        "cases": [
            {"case_id": "case-1", "status": "completed",
             "ranked_service_names": ["db"], "candidate_service_names": ["db"]},
            {"case_id": "case-2", "status": "completed",
             "prediction_outcome": "abstained_insufficient_evidence",
             "ranked_service_names": [], "candidate_service_names": []},
        ],
    })
    write_json(prediction_path.parent / "prediction_manifest.json", {
        "schema_version": 1,
        "prediction_file": prediction_path.name,
        "artifact_sha256": {prediction_path.name: sha256_file(prediction_path)},
    })
    write_json(labels_path, {
        "benchmark_name": "synthetic fixture", "benchmark_version": "fixture-1", "benchmark_split": "test",
        "cases": [
            {"case_id": case_id, "faulty_services": ["db"], "ground_truth_source": "synthetic test"}
            for case_id in ("case-1", "case-2")
        ],
    })
    score_frozen_predictions(prediction_path, labels_path, score_dir)
    snapshot = load_dashboard_snapshot(tmp_path)
    prediction, score = snapshot.frozen_bundles
    assert snapshot.dataset_classification == "synthetic"
    assert prediction.error is None and prediction.n_hashes == 1
    assert prediction.payload["n_cases_abstained"] == 1
    assert score.source_prediction == str(prediction_path.parent)
    assert score.payload["faulty_service_candidate_coverage"]["rate"] == 0.5
    assert score.payload["service_ranking_metrics"]["top_1_accuracy"] == 0.5

    monkeypatch.setenv("TRIAGE_ARTIFACT_ROOT", str(tmp_path))
    app = AppTest.from_file(str(REPO_ROOT / "app/dashboard.py"), default_timeout=20).run()
    assert not app.exception
    assert {tab.label for tab in app.tabs} >= {"Frozen predictions", "Independent scores"}

    (score_dir / "service_evaluation_summary.json").write_text("{}", encoding="utf-8")
    _, invalid_score = load_dashboard_snapshot(tmp_path).frozen_bundles
    assert invalid_score.payload is None
    assert "Checksum verification failed" in invalid_score.error


def test_missing_and_empty_artifact_roots_do_not_crash(tmp_path: Path) -> None:
    missing = load_dashboard_snapshot(tmp_path / "does_not_exist", repo_root=REPO_ROOT)
    assert missing.experiments == []
    assert missing.dataset_classification == "none"
    assert missing.warnings

    empty_dir = tmp_path / "empty_artifacts"
    empty_dir.mkdir()
    empty = load_dashboard_snapshot(empty_dir, repo_root=REPO_ROOT)
    assert empty.experiments == []
    assert empty.robustness_bundles == []
    assert empty.performance_bundles == []
    assert compute_overview_counts(empty)["total_experiments"] == 0


def test_corrupted_incomplete_and_unsupported_manifest_handling(tmp_path: Path) -> None:
    exp_root = tmp_path / "experiments"
    exp_root.mkdir()

    # 1. Malformed JSON manifest
    bad_json = exp_root / "bad_json_exp"
    bad_json.mkdir()
    (bad_json / "manifest.json").write_text("{not valid json", encoding="utf-8")

    # 2. Unsupported schema version
    bad_ver = exp_root / "bad_ver_exp"
    bad_ver.mkdir()
    (bad_ver / "manifest.json").write_text(
        json.dumps({"manifest_schema_version": "99.0.0", "experiment_id": "bad_ver_exp"}),
        encoding="utf-8",
    )

    # 3. Incomplete directory (config.json without manifest.json)
    incomplete = exp_root / "incomplete_exp"
    incomplete.mkdir()
    (incomplete / "config.json").write_text("{}", encoding="utf-8")

    # 4. Valid experiment alongside corrupted ones
    cfg = ExperimentConfig(
        experiment_name="valid_kw",
        run_kind="baseline",
        target_name="keyword_severity",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )
    run_rca_experiment(cfg, out_root=exp_root, experiment_id="valid_exp")

    snap = load_dashboard_snapshot(tmp_path, repo_root=REPO_ROOT)
    by_id = {e.experiment_id: e for e in snap.experiments}
    assert by_id["bad_json_exp"].status == "corrupted"
    assert by_id["bad_ver_exp"].status == "corrupted"
    assert "Unsupported manifest_schema_version" in (by_id["bad_ver_exp"].error_message or "")
    assert by_id["incomplete_exp"].status == "incomplete"
    assert by_id["valid_exp"].status == "completed"
    assert by_id["valid_exp"].verification["ok"] is True

    counts = compute_overview_counts(snap)
    assert counts["total_experiments"] == 4
    assert counts["completed"] == 1
    assert counts["corrupted_or_incomplete"] == 3


def test_filtering_and_integrity_tamper_detection(tmp_path: Path) -> None:
    exp_root = tmp_path / "experiments"
    for target, exp_id in [("keyword_severity", "e_kw"), ("rca_ablate_no_keywords", "e_ab")]:
        cfg = ExperimentConfig(
            experiment_name=exp_id,
            run_kind="baseline" if target == "keyword_severity" else "ablation",
            target_name=target,
            dataset_path=str(SYNTHETIC_RCA_FIXTURE),
        )
        run_rca_experiment(cfg, out_root=exp_root, experiment_id=exp_id)

    # Tamper with e_ab/summary.json
    (exp_root / "e_ab" / "summary.json").write_text('{"tampered":true}\n', encoding="utf-8")

    snap = load_dashboard_snapshot(tmp_path, repo_root=REPO_ROOT)
    assert len(filter_experiments(snap.experiments, run_kind="ablation")) == 1
    assert len(filter_experiments(snap.experiments, dataset_type="synthetic")) == 2
    assert len(filter_experiments(snap.experiments, search_id="e_kw")) == 1

    by_id = {e.experiment_id: e for e in snap.experiments}
    assert by_id["e_kw"].verification["ok"] is True
    assert by_id["e_ab"].verification["ok"] is False


def test_real_repo_artifacts_discovery_provenance_and_llm_status() -> None:
    snap = load_dashboard_snapshot(REPO_ROOT / "artifacts", repo_root=REPO_ROOT)
    assert len(snap.experiments) >= 3
    assert len(snap.robustness_bundles) >= 1
    assert len(snap.performance_bundles) >= 1
    assert snap.dataset_classification == "synthetic"

    llm = inspect_llm_availability(REPO_ROOT)
    assert llm.core_components_exist is True
    assert llm.adapters_implemented is True
    assert llm.llm_available is True
    assert llm.missing_modules == []
    assert all(b["status"] == "adapter_untested" for b in llm.blocked_baselines)
    assert all(b["core_components_exist"] is True and b["adapter_exists"] is True for b in llm.blocked_baselines)
    assert all(
        b["smoke_tested"] is False and b["benchmark_evaluated"] is False
        for b in llm.blocked_baselines
    )


def test_streamlit_dashboard_app_renders_empty_and_real_artifacts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Render on empty artifact root
    monkeypatch.setenv("TRIAGE_ARTIFACT_ROOT", str(tmp_path))
    at_empty = AppTest.from_file(str(REPO_ROOT / "app" / "dashboard.py"), default_timeout=15)
    at_empty.run()
    assert not at_empty.exception

    # 2. Render on real repository artifacts/
    monkeypatch.setenv("TRIAGE_ARTIFACT_ROOT", str(REPO_ROOT / "artifacts"))
    at_real = AppTest.from_file(str(REPO_ROOT / "app" / "dashboard.py"), default_timeout=20)
    at_real.run()
    assert not at_real.exception
    assert any("SYNTHETIC / DEMO ONLY" in w.value for w in at_real.warning)


def test_dashboard_loads_complete_partial_and_all_failure_experiments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    exp_root = tmp_path / "experiments"
    delegate = MockTriageAdapter()

    class PartialFailAdapter:
        def config_snapshot(self) -> ModelConfigSnapshot:
            return ModelConfigSnapshot(method_name="partial_dash")

        def run_case(self, case: IncidentInput) -> IncidentPrediction:
            if case.case_id == "syn_inc_001":
                raise TimeoutError("timed out")
            return delegate.run_case(case)

    class AllFailAdapter:
        def config_snapshot(self) -> ModelConfigSnapshot:
            return ModelConfigSnapshot(method_name="all_fail_dash")

        def run_case(self, case: IncidentInput) -> IncidentPrediction:
            raise RuntimeError(f"failed on {case.case_id}")

    cfg_ok = ExperimentConfig(
        experiment_name="ok_run",
        run_kind="baseline",
        target_name="keyword_severity",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )
    cfg_partial = ExperimentConfig(
        experiment_name="partial_run",
        run_kind="baseline",
        target_name="keyword_severity",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )
    cfg_fail = ExperimentConfig(
        experiment_name="fail_run",
        run_kind="baseline",
        target_name="keyword_severity",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )

    run_rca_experiment(cfg_ok, out_root=exp_root, experiment_id="exp_ok")
    run_rca_experiment(cfg_partial, out_root=exp_root, experiment_id="exp_partial", adapter_override=PartialFailAdapter())
    run_rca_experiment(cfg_fail, out_root=exp_root, experiment_id="exp_fail", adapter_override=AllFailAdapter())

    snap = load_dashboard_snapshot(tmp_path, repo_root=REPO_ROOT)
    by_id = {e.experiment_id: e for e in snap.experiments}

    assert by_id["exp_ok"].status == "completed"
    assert by_id["exp_ok"].metrics["rca_metrics"]["prediction_success_rate"] == pytest.approx(1.0)
    assert by_id["exp_ok"].metrics["rca_metrics"]["prediction_failure_rate"] == pytest.approx(0.0)
    assert len(by_id["exp_ok"].case_outcomes) == 4

    assert by_id["exp_partial"].status == "partial_failure"
    assert by_id["exp_partial"].metrics["rca_metrics"]["n_succeeded"] == 3
    assert by_id["exp_partial"].metrics["rca_metrics"]["n_failed"] == 1
    assert by_id["exp_partial"].metrics["rca_metrics"]["prediction_success_rate"] == pytest.approx(0.75)
    assert by_id["exp_partial"].metrics["rca_metrics"]["prediction_failure_rate"] == pytest.approx(0.25)
    partial_cases = {c["case_id"]: c for c in by_id["exp_partial"].case_outcomes}
    assert partial_cases["syn_inc_001"]["status"] == "timeout"
    assert partial_cases["syn_inc_001"]["error_type"] == "TimeoutError"
    assert partial_cases["syn_inc_001"]["scoring_status"] == "scored"
    assert partial_cases["syn_inc_002"]["status"] == "ok"

    assert by_id["exp_fail"].status == "failed"
    assert by_id["exp_fail"].metrics["rca_metrics"]["prediction_success_rate"] == pytest.approx(0.0)
    assert by_id["exp_fail"].metrics["rca_metrics"]["prediction_failure_rate"] == pytest.approx(1.0)
    assert all(c["status"] == "error" and c["error_type"] == "RuntimeError" for c in by_id["exp_fail"].case_outcomes)

    overview = compute_overview_counts(snap)
    assert overview["total_eval_cases"] == 12
    assert overview["total_predictions_succeeded"] == 7
    assert overview["total_predictions_failed"] == 5
    assert overview["total_cases_scored"] == 12
    assert overview["total_scoring_failures"] == 0
    assert overview["overall_prediction_success_rate"] == pytest.approx(7 / 12)
    assert overview["overall_prediction_failure_rate"] == pytest.approx(5 / 12)

    # Render Streamlit UI on mixed complete/partial/failed artifacts
    monkeypatch.setenv("TRIAGE_ARTIFACT_ROOT", str(tmp_path))
    at = AppTest.from_file(str(REPO_ROOT / "app" / "dashboard.py"), default_timeout=20)
    at.run()
    assert not at.exception


def test_dashboard_legacy_empty_and_malformed_prediction_artifacts(tmp_path: Path) -> None:
    exp_root = tmp_path / "experiments"

    # 1. Legacy artifact missing n_scored / n_scoring_failed / prediction_success_rate
    legacy_dir = exp_root / "legacy_exp"
    legacy_dir.mkdir(parents=True)
    (legacy_dir / "manifest.json").write_text(
        json.dumps({
            "manifest_schema_version": "1.0.0",
            "experiment_id": "legacy_exp",
            "experiment_name": "legacy",
            "run_kind": "baseline",
            "status": "partial_failure",
            "dataset": {"dataset_name": "ds", "is_synthetic": True},
            "baseline_or_ablation": {"name": "keyword_severity"},
            "evaluation_summary": {
                "rca_metrics": {
                    "n_incidents": 4,
                    "n_succeeded": 3,
                    "n_failed": 1,
                    "failed_prediction_rate": 0.25,
                    "top_1_accuracy": 0.5,
                    "mean_reciprocal_rank": 0.6,
                    "n_scoring_failed": None,
                }
            },
            "checksums": {},
        }),
        encoding="utf-8",
    )

    # 2. Experiment with empty predictions.jsonl
    empty_pred_dir = exp_root / "empty_preds_exp"
    empty_pred_dir.mkdir(parents=True)
    (empty_pred_dir / "manifest.json").write_text(
        json.dumps({
            "manifest_schema_version": "1.0.0",
            "experiment_id": "empty_preds_exp",
            "run_kind": "baseline",
            "status": "failed",
            "dataset": {"dataset_name": "ds", "is_synthetic": True},
            "baseline_or_ablation": {"name": "keyword_severity"},
            "checksums": {},
        }),
        encoding="utf-8",
    )
    (empty_pred_dir / "predictions.jsonl").write_text("", encoding="utf-8")

    # 3. Experiment with malformed line in predictions.jsonl and missing_ground_truth_case_ids
    malformed_dir = exp_root / "malformed_preds_exp"
    malformed_dir.mkdir(parents=True)
    (malformed_dir / "manifest.json").write_text(
        json.dumps({
            "manifest_schema_version": "1.0.0",
            "experiment_id": "malformed_preds_exp",
            "run_kind": "baseline",
            "status": "partial_failure",
            "dataset": {"dataset_name": "ds", "is_synthetic": True},
            "baseline_or_ablation": {"name": "keyword_severity"},
            "evaluation_summary": {
                "rca_metrics": {
                    "n_incidents": 2,
                    "n_succeeded": 1,
                    "n_failed": 1,
                    "n_scored": 1,
                    "n_scoring_failed": 1,
                    "missing_ground_truth_case_ids": ["c_extra"],
                }
            },
            "checksums": {},
        }),
        encoding="utf-8",
    )
    (malformed_dir / "predictions.jsonl").write_text(
        '{"case_id": "c_extra", "status": "ok", "ranked_services": ["db"], "latency_ms": 1.0}\n'
        '{not valid json\n',
        encoding="utf-8",
    )

    snap = load_dashboard_snapshot(tmp_path, repo_root=REPO_ROOT)
    by_id = {e.experiment_id: e for e in snap.experiments}

    # Legacy: missing n_scored stays None (not coerced to 0), rates derived safely
    leg_rca = by_id["legacy_exp"].metrics["rca_metrics"]
    assert leg_rca.get("n_scored") is None
    assert leg_rca["prediction_success_rate"] == pytest.approx(0.75)
    assert leg_rca["prediction_failure_rate"] == pytest.approx(0.25)

    # Empty predictions.jsonl surfaces warning
    assert by_id["empty_preds_exp"].case_outcomes == []
    assert by_id["empty_preds_exp"].case_load_warning == "predictions.jsonl is empty"

    # Malformed line is never turned into a success; missing_ground_truth is preserved
    mal = by_id["malformed_preds_exp"]
    assert "malformed record" in (mal.case_load_warning or "")
    assert mal.case_outcomes[0]["case_id"] == "c_extra"
    assert mal.case_outcomes[0]["scoring_status"] == "missing_ground_truth"
    assert mal.case_outcomes[1]["status"] == "corrupted"
    assert mal.case_outcomes[1]["error_type"] == "MalformedPredictionJSON"
    assert mal.case_outcomes[1]["scoring_status"] == "not_scored"
