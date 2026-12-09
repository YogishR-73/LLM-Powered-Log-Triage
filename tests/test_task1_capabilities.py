"""Tests for Task 1: API-based capability detection and stale-path cleanup."""
from __future__ import annotations

from pathlib import Path

import pytest

from evaluation.baselines import PENDING_RCA_BASELINES, build_pending_rca_baseline
from evaluation.capabilities import (
    CORE_API_SPECS,
    inspect_capabilities,
    inspect_core_apis,
)
from evaluation.dashboard_data import inspect_llm_availability
from experiments.rca_experiment_runner import PENDING_ABLATIONS

REPO_ROOT = Path(__file__).resolve().parents[1]

OBSOLETE_MEMBER3_PATHS = (
    "src/llm/prompts.py",
    "src/evidence/verifier.py",
    "src/ranking/rca_ranker.py",
    "src/pipeline/incident_pipeline.py",
)


def test_core_apis_verified_against_public_symbols() -> None:
    statuses = inspect_core_apis(REPO_ROOT)
    assert set(statuses) == {"llm", "retrieval", "verification", "rca", "pipeline"}
    for name, status in statuses.items():
        assert status.available is True, f"{name} failed: {status.error}"
        assert status.missing_symbols == ()
        assert status.checked_symbols == CORE_API_SPECS[name].required_symbols


def test_capabilities_distinguish_core_vs_adapter_smoke_and_benchmark() -> None:
    report = inspect_capabilities(REPO_ROOT)
    assert report.core_components_exist is True
    assert report.adapters_implemented is True
    assert report.llm_available is True
    assert report.missing_components == ()

    by_id = {cap.capability_id: cap for cap in report.capabilities}
    assert set(by_id) == {
        "B1_direct_llm",
        "B2_semantic_only_llm",
        "B3_evidence_grounded_llm",
        "llm_ablate_no_semantic",
        "llm_ablate_no_temporal",
        "llm_ablate_no_dependency",
        "llm_ablate_no_verification",
    }
    implemented_baselines = {
        "B1_direct_llm",
        "B2_semantic_only_llm",
        "B3_evidence_grounded_llm",
    }
    for capability_id, cap in by_id.items():
        assert cap.core_components_exist is True
        # Existence is the only claim made: no adapter is smoke-tested or benchmarked.
        assert cap.smoke_tested is False
        assert cap.benchmark_evaluated is False
        if capability_id in implemented_baselines:
            assert cap.adapter_exists is True
            assert cap.status == "adapter_untested"
        else:
            assert cap.adapter_exists is False
            assert cap.status == "pending_adapter"


def test_capability_state_transitions_and_missing_core_blocking(tmp_path: Path) -> None:
    # Missing core directories under tmp_path -> blocked_missing_core
    missing_report = inspect_capabilities(tmp_path)
    assert missing_report.core_components_exist is False
    assert missing_report.llm_available is False
    assert set(missing_report.missing_components) == set(CORE_API_SPECS)
    assert all(c.status == "blocked_missing_core" for c in missing_report.capabilities)

    # Simulated adapter lifecycle on real repo
    progressed = inspect_capabilities(
        REPO_ROOT,
        implemented_adapters={"B1_direct_llm", "B2_semantic_only_llm", "B3_evidence_grounded_llm"},
        smoke_tested_ids={"B1_direct_llm", "B2_semantic_only_llm"},
        benchmark_evaluated_ids={"B1_direct_llm"},
    )
    assert progressed.core_components_exist is True
    assert progressed.adapters_implemented is True
    assert progressed.llm_available is True

    by_id = {c.capability_id: c for c in progressed.capabilities}
    assert by_id["B1_direct_llm"].status == "benchmark_evaluated"
    assert by_id["B2_semantic_only_llm"].status == "smoke_tested_only"
    assert by_id["B3_evidence_grounded_llm"].status == "adapter_untested"
    assert by_id["llm_ablate_no_semantic"].status == "pending_adapter"


def test_dashboard_llm_availability_uses_capability_checks() -> None:
    info = inspect_llm_availability(REPO_ROOT)
    assert info.core_components_exist is True
    assert info.adapters_implemented is True
    assert info.llm_available is True
    assert info.missing_modules == []
    assert len(info.blocked_baselines) == 3
    assert len(info.capabilities) == 7
    assert set(info.core_components) == {"llm", "retrieval", "verification", "rca", "pipeline"}


def test_no_obsolete_member3_paths_in_member4_modules() -> None:
    files_to_check = (
        REPO_ROOT / "evaluation" / "baselines.py",
        REPO_ROOT / "evaluation" / "capabilities.py",
        REPO_ROOT / "evaluation" / "dashboard_data.py",
        REPO_ROOT / "experiments" / "rca_experiment_runner.py",
    )
    for file_path in files_to_check:
        text = file_path.read_text(encoding="utf-8")
        for obsolete in OBSOLETE_MEMBER3_PATHS:
            assert obsolete not in text, f"Obsolete path {obsolete!r} found in {file_path}"


def test_pending_baselines_and_ablations_point_to_real_modules() -> None:
    # B1, B2 and B3 are implemented and constructed via dependency injection, so no
    # adapter remains pending; unknown ids are still refused explicitly.
    assert PENDING_RCA_BASELINES == {}
    for former_id in ("B1_direct_llm", "B2_semantic_only_llm", "B3_evidence_grounded_llm"):
        with pytest.raises(ValueError, match="unknown pending baseline"):
            build_pending_rca_baseline(former_id)

    assert set(PENDING_ABLATIONS) == {
        "llm_ablate_no_semantic",
        "llm_ablate_no_temporal",
        "llm_ablate_no_dependency",
        "llm_ablate_no_verification",
    }
    for desc in PENDING_ABLATIONS.values():
        assert "Pending Member 4" in desc
        assert "Blocked on Member 3" not in desc
