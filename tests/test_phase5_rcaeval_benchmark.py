"""Phase 5 tests: multi-case RCAEval benchmark importer, split validation, B1/B2/B3 execution, and dashboard compatibility.

NOTE: All fixtures created in this test module are synthetic test bundles
(``is_synthetic: true``) used solely to verify importer, split, and runner logic.
They must never be reported as real RCAEval benchmark results.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from evaluation.dashboard_data import compute_overview_counts, load_dashboard_snapshot
from evaluation.pipeline_adapter import evaluate_fixture_with_adapter
from evaluation.rcaeval_loader import (
    assign_deterministic_splits,
    load_rcaeval_benchmark_dir,
    validate_rcaeval_splits,
)
from evaluation.schemas import IncidentCase, IncidentInput, IncidentPrediction, ModelConfigSnapshot
from experiments.rca_experiment_runner import (
    ExperimentConfig,
    build_rcaeval_experiment_config,
    run_rca_experiment,
    run_rcaeval_benchmark_experiment,
    verify_experiment_dir,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _write_synthetic_rcaeval_bundle(
    root: Path,
    *,
    include_splits: bool = True,
    with_groups: bool = False,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "dataset_metadata.json").write_text(
        json.dumps({
            "dataset_name": "RCAEval-RE2-Synthetic-Test",
            "dataset_version": "test-1.0",
            "source": "synthetic-unit-test",
            "license": "synthetic-test-only",
            "is_synthetic": True,
            "warning": "SYNTHETIC UNIT TEST FIXTURE ONLY",
        }),
        encoding="utf-8",
    )

    specs = [
        ("case_001", "db", "api", "train", "grp_a", "pool exhausted access_token=secret_abc_123"),
        ("case_002", "db", "cache", "train", "grp_a", "connection timeout user@example.com"),
        ("case_003", "api", "db", "train", "grp_b", "request failed 503"),
        ("case_004", "cache", "api", "dev", "grp_c", "eviction overload"),
        ("case_005", "db", "api", "test", "grp_d", "database connection refused"),
        ("case_006", "api", "cache", "test", "grp_e", "gateway unauthorized 401"),
    ]
    gt_cases = []
    for idx, (cid, rca_svc, other_svc, split_name, grp, msg) in enumerate(specs, start=1):
        entry: dict[str, object] = {
            "case_id": cid,
            "root_cause_service": rca_svc,
            "fault_type": "synthetic_fault",
        }
        if include_splits:
            entry["split"] = split_name
        if with_groups:
            entry["group_id"] = grp
        gt_cases.append(entry)

        case_dir = root / "cases" / cid
        case_dir.mkdir(parents=True, exist_ok=True)
        lines = [
            json.dumps({
                "timestamp_iso": f"2026-10-11T10:0{idx}:00Z",
                "severity": "ERROR",
                "service": rca_svc,
                "message": msg,
            }),
            json.dumps({
                "timestamp_iso": f"2026-10-11T10:0{idx}:05Z",
                "severity": "WARN",
                "service": other_svc,
                "message": "downstream warning",
            }),
        ]
        (case_dir / "normalized_logs.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    (root / "ground_truth.json").write_text(json.dumps({"cases": gt_cases}, indent=2), encoding="utf-8")
    return root


def test_load_rcaeval_bundle_valid_and_privacy_redacted(tmp_path: Path) -> None:
    bundle = _write_synthetic_rcaeval_bundle(tmp_path / "rcaeval_ok", include_splits=True, with_groups=True)
    fixture, audit, split_res = load_rcaeval_benchmark_dir(bundle)

    assert fixture.is_synthetic is True
    assert audit.n_cases == 6
    assert len(split_res.train_cases) == 3
    assert len(split_res.dev_cases) == 1
    assert len(split_res.test_cases) == 2
    assert split_res.split_methodology["mode"] == "official"

    # Sensitive values redacted before entering IncidentCase / IncidentInput
    c1_logs = "\n".join(fixture.cases[0].log_lines)
    c2_logs = "\n".join(fixture.cases[1].log_lines)
    assert "secret_abc_123" not in c1_logs
    assert "user@example.com" not in c2_logs


def test_rcaeval_loader_rejects_malformed_missing_and_duplicate_inputs(tmp_path: Path) -> None:
    # Missing directory
    with pytest.raises(FileNotFoundError):
        load_rcaeval_benchmark_dir(tmp_path / "missing_dir")

    # Empty ground_truth.json
    empty_gt = tmp_path / "empty_gt"
    empty_gt.mkdir()
    (empty_gt / "ground_truth.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="non-empty list"):
        load_rcaeval_benchmark_dir(empty_gt)

    # Duplicate case_id
    dup_dir = _write_synthetic_rcaeval_bundle(tmp_path / "dup_bundle")
    gt = json.loads((dup_dir / "ground_truth.json").read_text(encoding="utf-8"))
    gt["cases"].append(dict(gt["cases"][0]))
    (dup_dir / "ground_truth.json").write_text(json.dumps(gt), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate case_id"):
        load_rcaeval_benchmark_dir(dup_dir)

    # Malformed JSONL in case logs
    bad_jsonl = _write_synthetic_rcaeval_bundle(tmp_path / "bad_jsonl")
    (bad_jsonl / "cases" / "case_001" / "normalized_logs.jsonl").write_text("{bad json\n", encoding="utf-8")
    with pytest.raises(ValueError, match="malformed JSONL"):
        load_rcaeval_benchmark_dir(bad_jsonl)

    # Missing required root_cause_service
    missing_rc = _write_synthetic_rcaeval_bundle(tmp_path / "missing_rc")
    gt2 = json.loads((missing_rc / "ground_truth.json").read_text(encoding="utf-8"))
    del gt2["cases"][0]["root_cause_service"]
    (missing_rc / "ground_truth.json").write_text(json.dumps(gt2), encoding="utf-8")
    with pytest.raises(ValueError, match="root_cause_service"):
        load_rcaeval_benchmark_dir(missing_rc)

    # Invalid data types in ground_truth.json (case_id / root_cause_service / candidate_services)
    bad_type = _write_synthetic_rcaeval_bundle(tmp_path / "bad_type")
    gt3 = json.loads((bad_type / "ground_truth.json").read_text(encoding="utf-8"))
    gt3["cases"][0]["case_id"] = 123
    (bad_type / "ground_truth.json").write_text(json.dumps(gt3), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid case_id"):
        load_rcaeval_benchmark_dir(bad_type)

    bad_cand = _write_synthetic_rcaeval_bundle(tmp_path / "bad_cand")
    gt4 = json.loads((bad_cand / "ground_truth.json").read_text(encoding="utf-8"))
    gt4["cases"][0]["candidate_services"] = "db"
    (bad_cand / "ground_truth.json").write_text(json.dumps(gt4), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid candidate_services"):
        load_rcaeval_benchmark_dir(bad_cand)

    # Invalid split name
    bad_split = _write_synthetic_rcaeval_bundle(tmp_path / "bad_split")
    gt5 = json.loads((bad_split / "ground_truth.json").read_text(encoding="utf-8"))
    gt5["cases"][0]["split"] = "validation"
    (bad_split / "ground_truth.json").write_text(json.dumps(gt5), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid split"):
        load_rcaeval_benchmark_dir(bad_split)

    # Missing required field in normalized_logs.jsonl
    missing_svc = _write_synthetic_rcaeval_bundle(tmp_path / "missing_svc")
    (missing_svc / "cases" / "case_001" / "normalized_logs.jsonl").write_text(
        json.dumps({"timestamp_iso": "2026-10-11T10:01:00Z", "message": "no service"}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="service/container_name"):
        load_rcaeval_benchmark_dir(missing_svc)


def test_deterministic_grouped_split_reproducibility_and_leakage_rejection(tmp_path: Path) -> None:
    bundle = _write_synthetic_rcaeval_bundle(tmp_path / "no_official_splits", include_splits=False, with_groups=True)
    fix1, _, split1 = load_rcaeval_benchmark_dir(bundle, seed=123, use_official_splits=False)
    fix2, _, split2 = load_rcaeval_benchmark_dir(bundle, seed=123, use_official_splits=False)

    assert [(c.case_id, c.split) for c in fix1.cases] == [(c.case_id, c.split) for c in fix2.cases]
    assert split1.split_methodology["mode"] == "deterministic_grouped_seed"
    assert split1.split_methodology["seed"] == 123

    # case_001 and case_002 share grp_a -> must land in the exact same split
    split_by_id = {c.case_id: c.split for c in fix1.cases}
    assert split_by_id["case_001"] == split_by_id["case_002"]

    # Explicit related-case leakage across splits must be rejected
    bad_cases = [
        IncidentCase(
            case_id="x1",
            split="train",
            root_cause_service="db",
            candidate_services=["db", "api"],
            log_lines=["2026-10-11T10:00:00Z [ERROR] db: fail"],
        ),
        IncidentCase(
            case_id="x2",
            split="test",
            root_cause_service="db",
            candidate_services=["db", "api"],
            log_lines=["2026-10-11T10:01:00Z [ERROR] db: fail"],
        ),
    ]
    from evaluation.schemas import RCADatasetFixture

    bad_fix = RCADatasetFixture(
        dataset_name="leak-test",
        dataset_version="1.0",
        source="test",
        license="test",
        is_synthetic=True,
        cases=bad_cases,
    )
    with pytest.raises(ValueError, match="related-case leakage"):
        validate_rcaeval_splits(bad_fix, group_ids_by_case={"x1": "shared_grp", "x2": "shared_grp"})

    # Nested forbidden context keys still rejected
    with pytest.raises(ValidationError, match="ground-truth/label keys"):
        IncidentInput(
            case_id="c1",
            candidate_services=["db", "api"],
            log_lines=["2026-10-11T10:00:00Z [ERROR] db: fail"],
            context={"nested": [{"Root_Cause_Service": "db"}]},
        )


def test_multicase_b1_b2_b3_execution_artifacts_and_dashboard_loading(tmp_path: Path) -> None:
    bundle = _write_synthetic_rcaeval_bundle(tmp_path / "rcaeval_run", include_splits=True, with_groups=True)
    fixture, audit, split_res = load_rcaeval_benchmark_dir(bundle)

    fixture_path = tmp_path / "rcaeval_fixture.json"
    fixture_path.write_text(json.dumps(fixture.model_dump(mode="json"), indent=2), encoding="utf-8")

    # Verify label-free input isolation on multi-case fixture
    seen_types: list[type] = []

    class SpyAdapter:
        def config_snapshot(self) -> ModelConfigSnapshot:
            return ModelConfigSnapshot(method_name="spy")

        def run_case(self, case: IncidentInput) -> IncidentPrediction:
            seen_types.append(type(case))
            assert not hasattr(case, "root_cause_service")
            return IncidentPrediction(
                case_id=case.case_id,
                status="ok",
                ranked_services=list(case.candidate_services),
                latency_ms=0.5,
            )

    evaluate_fixture_with_adapter(fixture, SpyAdapter(), run_id="spy-rcaeval")
    assert seen_types == [IncidentInput] * 6

    exp_root = tmp_path / "artifacts" / "experiments"
    for target in ("majority_service", "first_error_timestamp", "keyword_severity"):
        cfg = build_rcaeval_experiment_config(
            experiment_name=f"rcaeval_{target}",
            run_kind="baseline",
            target_name=target,
            dataset_path=fixture_path,
            audit=audit,
            split_validation=split_res,
            split="test",
            seed=42,
        )
        out_dir, manifest = run_rca_experiment(cfg, out_root=exp_root, experiment_id=f"exp_{target}")
        assert manifest["status"] == "completed"
        assert manifest["dataset"]["eval_split"] == "test"
        assert manifest["dataset"]["eval_case_ids"] == ["case_005", "case_006"]
        assert manifest["dataset"]["split_methodology"]["mode"] == "official"
        assert manifest["dataset"]["dataset_bundle_sha256"] == audit.dataset_sha256
        assert verify_experiment_dir(out_dir)["ok"] is True

    # Phase 4 dashboard discovers and summarizes all 3 multi-case runs
    snap = load_dashboard_snapshot(tmp_path / "artifacts", repo_root=REPO_ROOT)
    assert len(snap.experiments) == 3
    overview = compute_overview_counts(snap)
    assert overview["total_experiments"] == 3
    assert overview["completed"] == 3
    assert overview["total_eval_cases"] == 6  # 2 test cases * 3 baselines
    assert overview["total_predictions_succeeded"] == 6
    assert overview["total_predictions_failed"] == 0
    assert overview["overall_prediction_success_rate"] == pytest.approx(1.0)


def test_multicase_partial_failure_denominators_ordering_and_no_gt_in_predictions(tmp_path: Path) -> None:
    bundle = _write_synthetic_rcaeval_bundle(tmp_path / "rcaeval_partial", include_splits=True, with_groups=True)
    # Add a 3rd test case so we have 3 test cases
    gt = json.loads((bundle / "ground_truth.json").read_text(encoding="utf-8"))
    gt["cases"].append({
        "case_id": "case_007",
        "root_cause_service": "cache",
        "fault_type": "synthetic_fault",
        "split": "test",
        "group_id": "grp_f",
    })
    (bundle / "ground_truth.json").write_text(json.dumps(gt, indent=2), encoding="utf-8")
    c7_dir = bundle / "cases" / "case_007"
    c7_dir.mkdir(parents=True, exist_ok=True)
    (c7_dir / "normalized_logs.jsonl").write_text(
        json.dumps({
            "timestamp_iso": "2026-10-11T10:07:00Z",
            "severity": "ERROR",
            "service": "cache",
            "message": "cache OOM",
        }) + "\n",
        encoding="utf-8",
    )

    fixture, audit, split_res = load_rcaeval_benchmark_dir(bundle)
    fixture_path = tmp_path / "rcaeval_partial_fixture.json"
    fixture_path.write_text(json.dumps(fixture.model_dump(mode="json"), indent=2), encoding="utf-8")

    class PartialFailAdapter:
        def config_snapshot(self) -> ModelConfigSnapshot:
            return ModelConfigSnapshot(method_name="partial_fail_test")

        def run_case(self, case: IncidentInput) -> IncidentPrediction:
            if case.case_id == "case_006":
                raise TimeoutError("simulated case timeout")
            return IncidentPrediction(
                case_id=case.case_id,
                status="ok",
                ranked_services=list(case.candidate_services),
                latency_ms=1.0,
            )

    exp_root = tmp_path / "artifacts" / "experiments"
    cfg = build_rcaeval_experiment_config(
        experiment_name="rcaeval_partial_fail",
        run_kind="baseline",
        target_name="keyword_severity",
        dataset_path=fixture_path,
        audit=audit,
        split_validation=split_res,
        split="test",
        seed=42,
    )
    out_dir, manifest = run_rca_experiment(
        cfg,
        out_root=exp_root,
        experiment_id="exp_partial_fail",
        adapter_override=PartialFailAdapter(),
    )
    assert manifest["status"] == "partial_failure"
    assert manifest["dataset"]["eval_case_ids"] == ["case_005", "case_006", "case_007"]
    assert verify_experiment_dir(out_dir)["ok"] is True

    summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    rca = summary["rca_metrics"]
    assert rca["n_incidents"] == 3
    assert rca["n_succeeded"] == 2
    assert rca["n_failed"] == 1
    assert rca["n_scored"] == 3
    assert rca["n_scoring_failed"] == 0
    assert rca["prediction_success_rate"] == pytest.approx(2.0 / 3.0)
    assert rca["prediction_failure_rate"] == pytest.approx(1.0 / 3.0)

    pred_lines = [
        json.loads(line)
        for line in (out_dir / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert [p["case_id"] for p in pred_lines] == ["case_005", "case_006", "case_007"]
    assert pred_lines[1]["status"] == "timeout"
    assert pred_lines[1]["error_type"] == "TimeoutError"
    for pred in pred_lines:
        assert "root_cause_service" not in pred
        assert "fault_type" not in pred

    snap = load_dashboard_snapshot(tmp_path / "artifacts", repo_root=REPO_ROOT)
    assert len(snap.experiments) == 1
    assert snap.experiments[0].status == "partial_failure"
    assert len(snap.experiments[0].case_outcomes) == 3


def test_rcaeval_path_traversal_and_symlink_escape_rejected(tmp_path: Path) -> None:
    import os
    import shutil

    # Path traversal in case_id
    for bad_id in ("../escape", "sub/case", "sub\\case", ".", "..", "C:drive"):
        bundle = _write_synthetic_rcaeval_bundle(tmp_path / f"trav_{abs(hash(bad_id))}")
        gt = json.loads((bundle / "ground_truth.json").read_text(encoding="utf-8"))
        gt["cases"][0]["case_id"] = bad_id
        (bundle / "ground_truth.json").write_text(json.dumps(gt), encoding="utf-8")
        with pytest.raises(ValueError, match="unsafe case_id|invalid case_id"):
            load_rcaeval_benchmark_dir(bundle)

    # Symlink escape (case directory or normalized_logs.jsonl pointing outside cases/)
    sym_bundle = _write_synthetic_rcaeval_bundle(tmp_path / "sym_bundle")
    outside_dir = tmp_path / "outside_secret_case"
    outside_dir.mkdir()
    outside_log = outside_dir / "normalized_logs.jsonl"
    outside_log.write_text(
        json.dumps({"timestamp_iso": "2026-10-11T10:00:00Z", "service": "db", "message": "outside"}) + "\n",
        encoding="utf-8",
    )
    target_case = sym_bundle / "cases" / "case_001"
    shutil.rmtree(target_case)
    try:
        os.symlink(outside_dir, target_case, target_is_directory=True)
    except OSError:
        pytest.skip("OS does not permit unprivileged directory symlinks in this environment")

    with pytest.raises(ValueError, match="escapes"):
        load_rcaeval_benchmark_dir(sym_bundle)


def test_rcaeval_complete_bundle_checksum_tracks_logs_and_metadata(tmp_path: Path) -> None:
    bundle = _write_synthetic_rcaeval_bundle(tmp_path / "checksum_bundle")
    fixture1, audit1, split_res = load_rcaeval_benchmark_dir(bundle)

    # Modifying a case's normalized_logs.jsonl must change dataset_sha256
    log_path = bundle / "cases" / "case_001" / "normalized_logs.jsonl"
    log_path.write_text(
        log_path.read_text(encoding="utf-8")
        + json.dumps({"timestamp_iso": "2026-10-11T10:09:00Z", "service": "db", "message": "extra line"})
        + "\n",
        encoding="utf-8",
    )
    _, audit2, _ = load_rcaeval_benchmark_dir(bundle)
    assert audit2.dataset_sha256 != audit1.dataset_sha256

    # Modifying dataset_metadata.json must also change dataset_sha256
    meta_path = bundle / "dataset_metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["dataset_version"] = "test-1.1"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    _, audit3, split_res3 = load_rcaeval_benchmark_dir(bundle)
    assert audit3.dataset_sha256 != audit2.dataset_sha256

    # Normal RCAEval benchmark workflow automatically propagates bundle checksum & split metadata
    # without manual injection, while preserving caller extra_params.
    out_dir, manifest = run_rcaeval_benchmark_experiment(
        bundle,
        target_name="first_error_timestamp",
        experiment_name="rcaeval_checksum_check",
        split="test",
        seed=42,
        extra_params={"custom_tag": "preserved"},
        out_root=tmp_path / "artifacts" / "experiments",
        experiment_id="exp_checksum",
    )
    assert manifest["dataset"]["dataset_bundle_sha256"] == audit3.dataset_sha256
    assert manifest["dataset"]["split_methodology"] == split_res3.split_methodology
    assert manifest["config"]["extra_params"]["custom_tag"] == "preserved"
    assert verify_experiment_dir(out_dir)["ok"] is True


def test_rcaeval_strict_metadata_split_and_candidate_validation(tmp_path: Path) -> None:
    # Non-boolean is_synthetic in dataset_metadata.json
    bad_syn = _write_synthetic_rcaeval_bundle(tmp_path / "bad_syn")
    meta = json.loads((bad_syn / "dataset_metadata.json").read_text(encoding="utf-8"))
    meta["is_synthetic"] = "false"
    (bad_syn / "dataset_metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ValueError, match="is_synthetic"):
        load_rcaeval_benchmark_dir(bad_syn)

    # Non-object dataset_metadata.json
    bad_meta_type = _write_synthetic_rcaeval_bundle(tmp_path / "bad_meta_type")
    (bad_meta_type / "dataset_metadata.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        load_rcaeval_benchmark_dir(bad_meta_type)

    # Non-string / unhashable split value (must raise ValueError, not TypeError)
    bad_split_type = _write_synthetic_rcaeval_bundle(tmp_path / "bad_split_type")
    gt = json.loads((bad_split_type / "ground_truth.json").read_text(encoding="utf-8"))
    gt["cases"][0]["split"] = ["train"]
    (bad_split_type / "ground_truth.json").write_text(json.dumps(gt), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid split"):
        load_rcaeval_benchmark_dir(bad_split_type)

    # Non-string or blank candidate_services entries (no silent str() coercion)
    for bad_cands in ([123, "db"], ["db", "  "]):
        bad_cand_bundle = _write_synthetic_rcaeval_bundle(tmp_path / f"bad_cands_{abs(hash(str(bad_cands)))}")
        gt_c = json.loads((bad_cand_bundle / "ground_truth.json").read_text(encoding="utf-8"))
        gt_c["cases"][0]["candidate_services"] = bad_cands
        (bad_cand_bundle / "ground_truth.json").write_text(json.dumps(gt_c), encoding="utf-8")
        with pytest.raises(ValueError, match="invalid candidate_services entry"):
            load_rcaeval_benchmark_dir(bad_cand_bundle)
