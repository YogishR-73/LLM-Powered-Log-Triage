"""Phase 3 unit tests: RCA experiment runner, manifests, ablations, verification, and reproduction."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from evaluation.schemas import IncidentInput, IncidentPrediction, ModelConfigSnapshot
from experiments.rca_experiment_runner import (
    MANIFEST_SCHEMA_VERSION,
    ExperimentConfig,
    main as runner_main,
    reproduce_experiment,
    run_pipeline_ablation,
    run_rca_experiment,
    verify_experiment_dir,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_RCA_FIXTURE = REPO_ROOT / "data" / "synthetic_rca_fixture.json"
SYNTHETIC_LOG_FIXTURE = REPO_ROOT / "data" / "synthetic_review1_incident.log"


# ---------------------------------------------------------------------------
# Experiment Execution & Collisions
# ---------------------------------------------------------------------------


def test_single_baseline_run_writes_complete_artifacts_and_verifies(tmp_path: Path) -> None:
    cfg = ExperimentConfig(
        experiment_name="smoke_keyword_severity",
        run_kind="baseline",
        target_name="keyword_severity",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
        seed=7,
    )
    out_dir, manifest = run_rca_experiment(cfg, out_root=tmp_path, experiment_id="exp_001")

    assert out_dir == (tmp_path / "exp_001").resolve()
    assert manifest["manifest_schema_version"] == MANIFEST_SCHEMA_VERSION
    assert manifest["status"] == "completed"
    assert manifest["random_seed"] == 7
    assert manifest["dataset"]["is_synthetic"] is True
    assert manifest["dataset"]["n_cases"] == 4
    if (REPO_ROOT / ".git").exists():
        assert manifest["git_commit"] is not None
        assert manifest["environment"]["git_unavailable_note"] is None
    else:
        assert manifest["git_commit"] is None
        assert "no .git directory" in manifest["environment"]["git_unavailable_note"]

    for fname in (
        "config.json",
        "manifest.json",
        "predictions.jsonl",
        "evaluation.json",
        "summary.json",
        "environment.json",
        "checksums.json",
        "run.log",
    ):
        assert (out_dir / fname).is_file()

    # Check predictions.jsonl has 4 lines
    pred_lines = (out_dir / "predictions.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(pred_lines) == 4

    # Verify checksums
    assert not (out_dir / "pipeline_outputs").exists()
    verification = verify_experiment_dir(out_dir)
    assert verification["ok"] is True
    assert verification["errors"] == []
    assert verification["n_hash_failures"] == 0
    assert verification["n_hashes_checked"] >= 7


def test_existing_directory_collision_is_rejected(tmp_path: Path) -> None:
    cfg = ExperimentConfig(
        experiment_name="collision_test",
        run_kind="baseline",
        target_name="first_error_timestamp",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )
    run_rca_experiment(cfg, out_root=tmp_path, experiment_id="same_id")
    with pytest.raises(FileExistsError, match="already exists"):
        run_rca_experiment(cfg, out_root=tmp_path, experiment_id="same_id")


def test_dataset_validation_failure_records_failed_manifest(tmp_path: Path) -> None:
    bad_dataset = tmp_path / "bad.json"
    bad_dataset.write_text("{not valid json", encoding="utf-8")

    cfg = ExperimentConfig(
        experiment_name="bad_dataset_test",
        run_kind="baseline",
        target_name="keyword_severity",
        dataset_path=str(bad_dataset),
    )
    out_dir, manifest = run_rca_experiment(cfg, out_root=tmp_path, experiment_id="exp_bad_ds")
    assert manifest["status"] == "failed"
    assert manifest["error"]["type"] == "ValueError"
    assert verify_experiment_dir(out_dir)["ok"] is True


def test_partial_failure_adapter_records_partial_failure_status(tmp_path: Path) -> None:
    class PartialFailAdapter:
        def config_snapshot(self) -> ModelConfigSnapshot:
            return ModelConfigSnapshot(method_name="partial_fail_mock")

        def run_case(self, case: IncidentInput) -> IncidentPrediction:
            assert isinstance(case, IncidentInput)
            if case.case_id == "syn_inc_001":
                return IncidentPrediction(
                    case_id=case.case_id,
                    status="invalid_output",
                    ranked_services=[],
                    latency_ms=1.0,
                    error_message="simulated schema failure",
                )
            return IncidentPrediction(
                case_id=case.case_id,
                status="ok",
                ranked_services=[case.candidate_services[0]],
                latency_ms=1.0,
            )

    cfg = ExperimentConfig(
        experiment_name="partial_fail",
        run_kind="baseline",
        target_name="keyword_severity",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )
    _, manifest = run_rca_experiment(
        cfg,
        out_root=tmp_path,
        experiment_id="exp_partial",
        adapter_override=PartialFailAdapter(),
    )
    assert manifest["status"] == "partial_failure"
    rca = manifest["evaluation_summary"]["rca_metrics"]
    assert rca["n_failed"] == 1
    assert rca["top_1_accuracy"] == pytest.approx(0.75)


def test_blocked_llm_baseline_and_unsupported_baseline_rejected(tmp_path: Path) -> None:
    # B1 is implemented but needs an injected client; without injection the run must
    # fail explicitly instead of substituting another adapter.
    blocked_cfg = ExperimentConfig(
        experiment_name="blocked",
        run_kind="baseline",
        target_name="B1_direct_llm",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )
    out_dir, blocked_manifest = run_rca_experiment(
        blocked_cfg, out_root=tmp_path, experiment_id="exp_no_injection"
    )
    assert blocked_manifest["status"] == "failed"
    assert blocked_manifest["error"]["type"] == "LLMAdapterConfigurationError"
    assert "requires explicit dependency injection" in blocked_manifest["error"]["message"]
    assert not (out_dir / "predictions.jsonl").exists()

    bad_cfg = ExperimentConfig(
        experiment_name="unknown",
        run_kind="baseline",
        target_name="nonexistent_baseline",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )
    _, bad_manifest = run_rca_experiment(bad_cfg, out_root=tmp_path, experiment_id="exp_unknown")
    assert bad_manifest["status"] == "failed"
    assert bad_manifest["error"]["type"] == "ValueError"


def test_cli_blocks_llm_baseline_without_injection(tmp_path: Path) -> None:
    # The CLI has no injection transport, so an LLM baseline records a failed run
    # rather than silently borrowing a deterministic baseline.
    exit_code = runner_main([
        "--baseline",
        "B1_direct_llm",
        "--dataset",
        str(SYNTHETIC_RCA_FIXTURE),
        "--out-root",
        str(tmp_path),
        "--experiment-id",
        "exp_cli_no_injection",
    ])
    assert exit_code == 1
    manifest = json.loads(
        (tmp_path / "exp_cli_no_injection" / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["status"] == "failed"
    assert manifest["error"]["type"] == "LLMAdapterConfigurationError"


# ---------------------------------------------------------------------------
# Artifact Tampering & Verification
# ---------------------------------------------------------------------------


def test_verifier_detects_modified_and_missing_artifacts(tmp_path: Path) -> None:
    cfg = ExperimentConfig(
        experiment_name="verify_tamper",
        run_kind="baseline",
        target_name="first_error_timestamp",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )
    out_dir, _ = run_rca_experiment(cfg, out_root=tmp_path, experiment_id="exp_tamper")

    # Tamper with summary.json
    (out_dir / "summary.json").write_text('{"tampered": true}\n', encoding="utf-8")
    res_mod = verify_experiment_dir(out_dir)
    assert res_mod["ok"] is False
    assert any(c["artifact"] == "summary.json" and c["status"] == "hash_mismatch" for c in res_mod["checks"])

    # Delete predictions.jsonl
    (out_dir / "predictions.jsonl").unlink()
    res_miss = verify_experiment_dir(out_dir)
    assert res_miss["ok"] is False
    assert any(c["artifact"] == "predictions.jsonl" and c["status"] == "missing" for c in res_miss["checks"])


@pytest.mark.parametrize(
    ("change", "expected_error"),
    [
        ("empty_manifest", "required artifacts missing"),
        ("unlisted_prediction", "required artifacts missing"),
        ("divergent_map", "differs from the manifest's payload checksum map"),
        ("divergent_inventory", "output_artifacts differs"),
        ("status_mismatch", "status differs from the manifest"),
    ],
)
def test_verifier_rejects_inconsistent_manifests_without_hash_failures(
    tmp_path: Path, change: str, expected_error: str
) -> None:
    config = ExperimentConfig(
        experiment_name="verify_coverage",
        run_kind="baseline",
        target_name="first_error_timestamp",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )
    directory, manifest = run_rca_experiment(config, out_root=tmp_path)
    checksums_path = directory / "checksums.json"
    checksums = json.loads(checksums_path.read_bytes())
    if change == "empty_manifest":
        manifest["checksums"] = {}
        manifest["output_artifacts"] = []
    elif change == "divergent_inventory":
        manifest["output_artifacts"].remove("predictions.jsonl")
    elif change == "status_mismatch":
        manifest["status"] = "failed"
    else:
        del checksums["predictions.jsonl"]
        checksums_path.write_text(json.dumps(checksums), encoding="utf-8")
        manifest["checksums"]["checksums.json"] = hashlib.sha256(checksums_path.read_bytes()).hexdigest()
        if change == "unlisted_prediction":
            del manifest["checksums"]["predictions.jsonl"]
            manifest["output_artifacts"].remove("predictions.jsonl")
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    report = verify_experiment_dir(directory)
    assert report["n_hash_failures"] == 0
    assert report["ok"] is False
    assert any(expected_error in error for error in report["errors"])


# ---------------------------------------------------------------------------
# Ablations & Reproduction
# ---------------------------------------------------------------------------


def test_rca_heuristic_ablations_and_reproduction(tmp_path: Path) -> None:
    ab_ids = ("rca_full_heuristic", "rca_ablate_no_keywords", "rca_ablate_no_severity")
    manifests = []
    dirs = []
    for ab_id in ab_ids:
        cfg = ExperimentConfig(
            experiment_name=f"ab_{ab_id}",
            run_kind="ablation",
            target_name=ab_id,
            dataset_path=str(SYNTHETIC_RCA_FIXTURE),
            seed=11,
        )
        d, m = run_rca_experiment(cfg, out_root=tmp_path, experiment_id=f"exp_{ab_id}")
        dirs.append(d)
        manifests.append(m)
        assert m["status"] == "completed"
        assert verify_experiment_dir(d)["ok"] is True

    assert manifests[1]["baseline_or_ablation"]["ablation"]["changed_parameter"] == "use_keywords"
    assert manifests[2]["baseline_or_ablation"]["ablation"]["changed_parameter"] == "use_severity"

    # Reproduce first ablation from its saved config.json into a new directory
    repro_dir, repro_manifest = reproduce_experiment(
        dirs[0] / "config.json",
        out_root=tmp_path,
        experiment_id="exp_repro_001",
    )
    assert repro_manifest["status"] == "completed"
    assert repro_manifest["config"] == manifests[0]["config"]
    assert (
        repro_manifest["evaluation_summary"]["rca_metrics"]["mean_reciprocal_rank"]
        == manifests[0]["evaluation_summary"]["rca_metrics"]["mean_reciprocal_rank"]
    )
    assert verify_experiment_dir(repro_dir)["ok"] is True


def test_pipeline_clustering_ablations_execute_and_verify(tmp_path: Path) -> None:
    for ab_id in ("pipeline_default", "pipeline_ablate_raw_message", "pipeline_ablate_dbscan"):
        cfg = ExperimentConfig(
            experiment_name=f"pipe_{ab_id}",
            run_kind="ablation",
            target_name=ab_id,
            dataset_path=str(SYNTHETIC_LOG_FIXTURE),
            seed=0,
        )
        out_dir, manifest = run_pipeline_ablation(cfg, out_root=tmp_path, experiment_id=f"exp_{ab_id}")
        assert manifest["status"] == "completed"
        assert manifest["evaluation_summary"]["n_events"] == 10
        verification = verify_experiment_dir(out_dir)
        assert verification["ok"] is True
        assert verification["errors"] == []


@pytest.mark.parametrize(
    ("change", "artifact", "expected_error"),
    [
        ("missing_file", "events.jsonl", "pipeline artifact missing from outer manifest"),
        ("missing_file", "templates.json", "pipeline artifact missing from outer manifest"),
        ("digest_conflict", "events.jsonl", "pipeline artifact digest differs between manifests"),
        ("nested_omission", "templates.json", "outer pipeline artifact missing from nested manifest"),
        ("unsafe_path", "../summary.json", "unsafe pipeline run manifest artifact path"),
    ],
)
def test_verifier_reconciles_nested_pipeline_artifact_inventory(
    tmp_path: Path, change: str, artifact: str, expected_error: str
) -> None:
    config = ExperimentConfig(
        experiment_name="verify_pipeline_inventory",
        run_kind="ablation",
        target_name="pipeline_default",
        dataset_path=str(SYNTHETIC_LOG_FIXTURE),
    )
    directory, manifest = run_pipeline_ablation(config, out_root=tmp_path)
    checksums_path = directory / "checksums.json"
    nested_path = directory / "pipeline_outputs" / "run_manifest.json"
    checksums = json.loads(checksums_path.read_bytes())
    nested = json.loads(nested_path.read_bytes())
    outer_name = f"pipeline_outputs/{artifact}"

    if change == "missing_file":
        assert artifact in nested["artifacts"]
        (directory / outer_name).unlink()
        del checksums[outer_name]
        manifest["output_artifacts"].remove(outer_name)
    else:
        if change == "nested_omission":
            del nested["artifacts"][artifact]
        else:
            nested["artifacts"][artifact] = "0" * 64
        nested_path.write_text(json.dumps(nested), encoding="utf-8")
        checksums["pipeline_outputs/run_manifest.json"] = hashlib.sha256(nested_path.read_bytes()).hexdigest()

    checksums_path.write_text(json.dumps(checksums), encoding="utf-8")
    manifest["checksums"] = {
        **checksums,
        "checksums.json": hashlib.sha256(checksums_path.read_bytes()).hexdigest(),
    }
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    verification = verify_experiment_dir(directory)
    assert verification["n_hash_failures"] == 0
    assert verification["ok"] is False
    assert any(expected_error in error and artifact in error for error in verification["errors"])


def _write_split_fixture(
    path: Path,
    *,
    train_services: list[str],
    test_services: list[str],
    dev_services: list[str] | None = None,
) -> Path:
    cases = []
    for idx, svc in enumerate(train_services, start=1):
        cases.append({
            "case_id": f"train_{idx:03d}",
            "split": "train",
            "description": f"Training incident {idx}",
            "fault_type": "synthetic",
            "root_cause_service": svc,
            "root_cause_event_id": None,
            "candidate_services": ["db", "api", "cache"],
            "log_lines": [f"2026-10-11 10:00:0{idx % 10} [ERROR] {svc}: synthetic failure"],
        })
    for idx, svc in enumerate(dev_services or [], start=1):
        cases.append({
            "case_id": f"dev_{idx:03d}",
            "split": "dev",
            "description": f"Dev incident {idx}",
            "fault_type": "synthetic",
            "root_cause_service": svc,
            "root_cause_event_id": None,
            "candidate_services": ["db", "api", "cache"],
            "log_lines": [f"2026-10-11 11:00:0{idx % 10} [ERROR] {svc}: synthetic failure"],
        })
    for idx, svc in enumerate(test_services, start=1):
        cases.append({
            "case_id": f"test_{idx:03d}",
            "split": "test",
            "description": f"Test incident {idx}",
            "fault_type": "synthetic",
            "root_cause_service": svc,
            "root_cause_event_id": None,
            "candidate_services": ["db", "api", "cache"],
            "log_lines": [f"2026-10-11 12:00:0{idx % 10} [ERROR] {svc}: synthetic failure"],
        })
    payload = {
        "schema_version": "1.0.0",
        "dataset_name": "synthetic-split-test",
        "dataset_version": "1.0.0",
        "source": "unit-test",
        "license": "test",
        "is_synthetic": True,
        "cases": cases,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def test_cli_suite_and_list_commands(tmp_path: Path) -> None:
    assert runner_main(["--list-baselines"]) == 0
    assert runner_main(["--list-ablations"]) == 0
    split_fixture = _write_split_fixture(
        tmp_path / "split_fixture.json",
        train_services=["api", "api", "db"],
        test_services=["db", "cache"],
    )
    out_dir = tmp_path / "suite_out"
    rc = runner_main([
        "--suite",
        "--dataset",
        str(split_fixture),
        "--split",
        "test",
        "--out-root",
        str(out_dir),
    ])
    assert rc == 0
    created_dirs = [p for p in out_dir.iterdir() if p.is_dir()]
    assert len(created_dirs) == 3
    for d in created_dirs:
        assert verify_experiment_dir(d)["ok"] is True


def test_majority_baseline_smoke_only_fixture_rejected(tmp_path: Path) -> None:
    cfg = ExperimentConfig(
        experiment_name="smoke_majority_rejected",
        run_kind="baseline",
        target_name="majority_service",
        dataset_path=str(SYNTHETIC_RCA_FIXTURE),
    )
    out_dir, manifest = run_rca_experiment(cfg, out_root=tmp_path, experiment_id="exp_smoke_maj")
    assert manifest["status"] == "failed"
    assert manifest["error"]["type"] == "ValueError"
    assert manifest["evaluation_summary"] is None or "rca_metrics" not in (manifest["evaluation_summary"] or {})
    assert verify_experiment_dir(out_dir)["ok"] is True


def test_majority_baseline_uses_train_split_only_and_is_invariant_to_test_labels(tmp_path: Path) -> None:
    ds_a = _write_split_fixture(
        tmp_path / "ds_a.json",
        train_services=["api", "api", "api", "db"],
        test_services=["db", "cache"],
    )
    ds_b = _write_split_fixture(
        tmp_path / "ds_b.json",
        train_services=["api", "api", "api", "db"],
        test_services=["api", "api"],
    )

    cfg_a = ExperimentConfig(
        experiment_name="maj_a",
        run_kind="baseline",
        target_name="majority_service",
        dataset_path=str(ds_a),
        split="test",
    )
    cfg_b = ExperimentConfig(
        experiment_name="maj_b",
        run_kind="baseline",
        target_name="majority_service",
        dataset_path=str(ds_b),
        split="test",
    )

    dir_a, man_a = run_rca_experiment(cfg_a, out_root=tmp_path, experiment_id="exp_maj_a")
    dir_b, man_b = run_rca_experiment(cfg_b, out_root=tmp_path, experiment_id="exp_maj_b")

    assert man_a["status"] == "completed"
    assert man_b["status"] == "completed"
    assert man_a["dataset"]["train_case_ids"] == ["train_001", "train_002", "train_003", "train_004"]
    assert man_a["dataset"]["eval_case_ids"] == ["test_001", "test_002"]
    assert set(man_a["dataset"]["train_case_ids"]).isdisjoint(set(man_a["dataset"]["eval_case_ids"]))

    preds_a = [json.loads(line) for line in (dir_a / "predictions.jsonl").read_text(encoding="utf-8").splitlines()]
    preds_b = [json.loads(line) for line in (dir_b / "predictions.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [p["ranked_services"] for p in preds_a] == [["api", "db", "cache"], ["api", "db", "cache"]]
    assert [p["ranked_services"] for p in preds_b] == [p["ranked_services"] for p in preds_a]
    assert man_a["evaluation_summary"]["rca_metrics"]["top_1_accuracy"] == pytest.approx(0.0)
    assert man_b["evaluation_summary"]["rca_metrics"]["top_1_accuracy"] == pytest.approx(1.0)


def test_majority_baseline_rejects_train_as_eval_split_and_duplicate_ids(tmp_path: Path) -> None:
    ds = _write_split_fixture(
        tmp_path / "ds.json",
        train_services=["api", "db"],
        test_services=["db"],
    )
    bad_eval_cfg = ExperimentConfig(
        experiment_name="maj_eval_train",
        run_kind="baseline",
        target_name="majority_service",
        dataset_path=str(ds),
        split="train",
    )
    _, man = run_rca_experiment(bad_eval_cfg, out_root=tmp_path, experiment_id="exp_bad_eval")
    assert man["status"] == "failed"
    assert man["error"]["type"] == "ValueError"

    raw = json.loads(ds.read_text(encoding="utf-8"))
    raw["cases"][2]["case_id"] = raw["cases"][0]["case_id"]
    dup_ds = tmp_path / "dup_ds.json"
    dup_ds.write_text(json.dumps(raw), encoding="utf-8")
    dup_cfg = ExperimentConfig(
        experiment_name="dup_ids",
        run_kind="baseline",
        target_name="majority_service",
        dataset_path=str(dup_ds),
        split="test",
    )
    _, dup_man = run_rca_experiment(dup_cfg, out_root=tmp_path, experiment_id="exp_dup")
    assert dup_man["status"] == "failed"
    assert dup_man["error"]["type"] == "ValidationError"
