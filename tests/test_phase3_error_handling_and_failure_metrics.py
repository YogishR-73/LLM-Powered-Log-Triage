"""Phase 3 tests: per-case error isolation, failure metrics, and artifact preservation."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from evaluation.baselines import (
    FirstErrorTimestampBaseline,
    KeywordSeverityHeuristicBaseline,
    MajorityServiceBaseline,
)
from evaluation.dataset_loader import load_rca_fixture
from evaluation.metrics import rca_evaluation_metrics
from evaluation.pipeline_adapter import MockTriageAdapter, evaluate_fixture_with_adapter
from evaluation.schemas import IncidentInput, IncidentPrediction, ModelConfigSnapshot
import experiments.rca_experiment_runner as experiment_runner
from experiments.rca_experiment_runner import (
    ExperimentConfig,
    run_rca_experiment,
    verify_experiment_dir,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_RCA_FIXTURE = REPO_ROOT / "data" / "synthetic_rca_fixture.json"


def test_single_and_multiple_case_failures_continue_and_preserve_order() -> None:
    fixture, _ = load_rca_fixture(SYNTHETIC_RCA_FIXTURE)
    delegate = MockTriageAdapter()

    class MixedFailureAdapter:
        def config_snapshot(self) -> ModelConfigSnapshot:
            return ModelConfigSnapshot(method_name="mixed_failure_adapter")

        def run_case(self, case: IncidentInput) -> IncidentPrediction:
            assert isinstance(case, IncidentInput)
            if case.case_id == "syn_inc_001":
                raise TimeoutError("provider timed out\nTraceback secret=xyz")
            if case.case_id == "syn_inc_003":
                raise json.JSONDecodeError("Expecting value", "{bad", 1)
            return delegate.run_case(case)

    result = evaluate_fixture_with_adapter(fixture, MixedFailureAdapter(), run_id="mixed-fail-001")
    assert [p.case_id for p in result.predictions] == [c.case_id for c in fixture.cases]

    by_id = {p.case_id: p for p in result.predictions}
    assert by_id["syn_inc_001"].status == "timeout"
    assert by_id["syn_inc_001"].error_type == "TimeoutError"
    assert "\n" not in (by_id["syn_inc_001"].error_message or "")
    assert by_id["syn_inc_001"].ranked_services == []

    assert by_id["syn_inc_002"].status == "ok"
    assert by_id["syn_inc_003"].status == "invalid_output"
    assert by_id["syn_inc_003"].error_type == "JSONDecodeError"
    assert by_id["syn_inc_004"].status == "ok"

    assert result.summary.n_incidents == 4
    assert result.summary.n_succeeded == 2
    assert result.summary.n_failed == 2
    assert result.summary.n_scored == 4
    assert result.summary.n_scoring_failed == 0
    assert result.summary.prediction_success_rate == pytest.approx(0.5)
    assert result.summary.prediction_failure_rate == pytest.approx(0.5)
    assert result.summary.top_1_accuracy == pytest.approx(0.5)


def test_evaluation_json_excludes_timeout_from_structured_output_failures(tmp_path: Path) -> None:
    class OneTimeoutAdapter(MockTriageAdapter):
        def run_case(self, case: IncidentInput) -> IncidentPrediction:
            if case.case_id == "syn_inc_001":
                raise TimeoutError("offline timeout")
            return super().run_case(case)

    config = ExperimentConfig(
        experiment_name="one_timeout",
        run_kind="baseline",
        target_name="keyword_severity",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )
    directory, manifest = run_rca_experiment(config, out_root=tmp_path, adapter_override=OneTimeoutAdapter())
    metrics = manifest["evaluation_summary"]["rca_metrics"]
    assert metrics["n_timeout"] == 1
    assert metrics["n_invalid_output"] == 0
    summary = json.loads((directory / "evaluation.json").read_bytes())["summary"]
    assert summary["prediction_failure_rate"] == pytest.approx(0.25)
    assert summary["structured_output_failure_rate"] == 0.0


@pytest.mark.parametrize("tamper", [False, True], ids=["verified", "tampered"])
def test_runner_opens_separate_labels_only_after_verifying_predictions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tamper: bool
) -> None:
    raw = json.loads(SYNTHETIC_RCA_FIXTURE.read_bytes())
    labels = []
    for case in raw["cases"]:
        label = {"case_id": case["case_id"], "split": case["split"]}
        for name in ("root_cause_service", "root_cause_event_id", "fault_type"):
            label[name] = case.pop(name)
        labels.append(label)
    input_path = tmp_path / "inputs.json"
    input_path.write_text(json.dumps(raw), encoding="utf-8")
    labels_path = tmp_path / "held-out-labels.json"
    verify = experiment_runner.verify_prediction_bundle
    load_truths = experiment_runner.load_comparison_truths
    stages = []

    def verify_predictions(path: Path):
        assert not labels_path.exists()
        stages.append("verify")
        if tamper:
            path.write_text('{"prediction_mode": "ground_truth_blind"}', encoding="utf-8")
        bundle = verify(path)
        assert all(not {"root_cause_service", "fault_type"} & row.keys() for row in bundle[0]["cases"])
        labels_path.write_text(json.dumps(labels), encoding="utf-8")
        return bundle

    def read_labels(*args, **kwargs):
        stages.append("score")
        assert labels_path.is_file()
        return load_truths(*args, **kwargs)

    monkeypatch.setattr(experiment_runner, "verify_prediction_bundle", verify_predictions)
    monkeypatch.setattr(experiment_runner, "load_comparison_truths", read_labels)
    config = ExperimentConfig(
        experiment_name="frozen_comparison",
        run_kind="baseline",
        target_name="first_error_timestamp",
        dataset_path=str(input_path),
        held_out_labels_path=str(labels_path),
    )
    directory, manifest = run_rca_experiment(config, out_root=tmp_path / "runs")
    monkeypatch.setattr(experiment_runner, "verify_prediction_bundle", verify)
    if tamper:
        assert stages == ["verify"]
        assert manifest["status"] == "failed"
        assert "artifact hash mismatch" in manifest["error"]["message"]
        assert not (directory / "evaluation.json").exists()
        assert verify_experiment_dir(directory)["ok"] is False
    else:
        assert stages == ["verify", "score"]
        assert manifest["status"] == "completed"
        assert manifest["prediction_manifest_sha256"]
        assert manifest["evaluation_summary"]["rca_metrics"]["top_1_accuracy"] == 1.0
        assert verify_experiment_dir(directory)["ok"]


def test_all_cases_fail_and_no_cases_fail_boundaries(tmp_path: Path) -> None:
    fixture, _ = load_rca_fixture(SYNTHETIC_RCA_FIXTURE)

    class AllFailAdapter:
        def config_snapshot(self) -> ModelConfigSnapshot:
            return ModelConfigSnapshot(method_name="all_fail")

        def run_case(self, case: IncidentInput) -> IncidentPrediction:
            raise RuntimeError(f"boom on {case.case_id}")

    cfg = ExperimentConfig(
        experiment_name="all_fail_exp",
        run_kind="baseline",
        target_name="keyword_severity",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )
    out_dir, manifest = run_rca_experiment(
        cfg,
        out_root=tmp_path,
        experiment_id="exp_all_fail",
        adapter_override=AllFailAdapter(),
    )
    assert manifest["status"] == "failed"
    assert verify_experiment_dir(out_dir)["ok"] is True

    summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    rca = summary["rca_metrics"]
    assert rca["n_incidents"] == 4
    assert rca["n_succeeded"] == 0
    assert rca["n_failed"] == 4
    assert rca["n_error"] == 4
    assert rca["prediction_success_rate"] == pytest.approx(0.0)
    assert rca["prediction_failure_rate"] == pytest.approx(1.0)
    assert rca["top_1_accuracy"] == pytest.approx(0.0)
    assert rca["top_1_accuracy_on_succeeded"] is None
    assert [s["status"] for s in summary["case_statuses"]] == ["error", "error", "error", "error"]

    pred_lines = (out_dir / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(pred_lines) == 4
    assert [json.loads(line)["case_id"] for line in pred_lines] == [c.case_id for c in fixture.cases]

    # No cases fail boundary
    ok_res = evaluate_fixture_with_adapter(fixture, MockTriageAdapter(), run_id="no-fail")
    assert ok_res.summary.n_incidents == 4
    assert ok_res.summary.n_succeeded == 4
    assert ok_res.summary.n_failed == 0
    assert ok_res.summary.prediction_success_rate == pytest.approx(1.0)
    assert ok_res.summary.prediction_failure_rate == pytest.approx(0.0)


def test_bad_adapter_return_type_and_case_id_mismatch_are_isolated() -> None:
    fixture, _ = load_rca_fixture(SYNTHETIC_RCA_FIXTURE)
    delegate = MockTriageAdapter()

    class BadReturnAdapter:
        def config_snapshot(self) -> ModelConfigSnapshot:
            return ModelConfigSnapshot(method_name="bad_return")

        def run_case(self, case: IncidentInput) -> IncidentPrediction:
            if case.case_id == "syn_inc_001":
                return {"case_id": case.case_id}  # type: ignore[return-value]
            if case.case_id == "syn_inc_002":
                return IncidentPrediction(
                    case_id="wrong_id",
                    status="ok",
                    ranked_services=list(case.candidate_services),
                    latency_ms=1.0,
                )
            return delegate.run_case(case)

    result = evaluate_fixture_with_adapter(fixture, BadReturnAdapter(), run_id="bad-ret")
    by_id = {p.case_id: p for p in result.predictions}
    assert by_id["syn_inc_001"].status == "invalid_output"
    assert by_id["syn_inc_001"].error_type == "InvalidPredictionType"
    assert by_id["syn_inc_002"].status == "invalid_output"
    assert by_id["syn_inc_002"].error_type == "CaseIdMismatch"
    assert by_id["syn_inc_003"].status == "ok"
    assert by_id["syn_inc_004"].status == "ok"
    assert result.summary.n_failed == 2
    assert result.summary.n_succeeded == 2


def test_scoring_failures_distinguished_from_prediction_failures() -> None:
    @dataclass(frozen=True)
    class _CaseStub:
        case_id: str
        root_cause_service: str | None

    cases = [
        _CaseStub("c1", "db"),
        _CaseStub("c2", ""),       # missing/blank ground truth -> scoring failure
        _CaseStub("c3", "api"),
    ]
    preds = [
        IncidentPrediction(case_id="c1", status="ok", ranked_services=["db", "api"], latency_ms=1.0),
        IncidentPrediction(case_id="c2", status="ok", ranked_services=["api"], latency_ms=1.0),
        IncidentPrediction(case_id="c3", status="error", ranked_services=[], latency_ms=1.0, error_message="fail"),
        IncidentPrediction(case_id="c_extra", status="ok", ranked_services=["db"], latency_ms=1.0),
    ]
    metrics = rca_evaluation_metrics(preds, cases, ks=(1,))
    assert metrics["n_incidents"] == 3
    assert metrics["n_succeeded"] == 2
    assert metrics["n_failed"] == 1
    assert metrics["n_scored"] == 2
    assert metrics["n_scoring_failed"] == 2  # c2 invalid gt + c_extra missing gt
    assert metrics["n_missing_ground_truth"] == 1
    assert metrics["missing_ground_truth_case_ids"] == ["c_extra"]
    assert metrics["prediction_success_rate"] == pytest.approx(2 / 3)
    assert metrics["prediction_failure_rate"] == pytest.approx(1 / 3)
    assert metrics["top_1_accuracy"] == pytest.approx(0.5)  # 1 hit out of 2 scored
    assert metrics["top_1_accuracy_on_succeeded"] == pytest.approx(1.0)  # c1 hit out of 1 scored+succeeded


def test_systemic_not_implemented_error_is_not_swallowed() -> None:
    fixture, _ = load_rca_fixture(SYNTHETIC_RCA_FIXTURE)

    class SystemicAdapter:
        def config_snapshot(self) -> ModelConfigSnapshot:
            return ModelConfigSnapshot(method_name="systemic")

        def run_case(self, case: IncidentInput) -> IncidentPrediction:
            raise NotImplementedError("blocked integration")

    with pytest.raises(NotImplementedError, match="blocked integration"):
        evaluate_fixture_with_adapter(fixture, SystemicAdapter(), run_id="sys-err")


def test_b1_b2_b3_and_partial_failure_manifest_artifacts_consistent(tmp_path: Path) -> None:
    fixture, _ = load_rca_fixture(SYNTHETIC_RCA_FIXTURE)
    train_cases = [
        c.model_copy(update={"case_id": f"tr_{c.case_id}", "split": "train"}).to_ground_truth()
        for c in fixture.cases
    ]
    for adapter in (
        MajorityServiceBaseline(train_cases=train_cases),
        FirstErrorTimestampBaseline(),
        KeywordSeverityHeuristicBaseline(),
    ):
        res = evaluate_fixture_with_adapter(fixture, adapter, run_id=f"ok-{adapter.config_snapshot().method_name}")
        assert res.summary.n_succeeded == 4
        assert res.summary.n_failed == 0
        assert res.summary.prediction_success_rate == pytest.approx(1.0)
