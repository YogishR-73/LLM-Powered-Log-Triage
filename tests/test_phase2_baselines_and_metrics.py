"""Phase 2 unit tests: clustering, RCA, classification, evidence, efficiency, and baselines."""
from __future__ import annotations

from pathlib import Path

import pytest

from evaluation.baselines import (
    PENDING_RCA_BASELINES,
    FirstErrorTimestampBaseline,
    KeywordSeverityHeuristicBaseline,
    MajorityServiceBaseline,
    build_pending_rca_baseline,
)
from evaluation.dataset_loader import load_rca_fixture
from evaluation.metrics import (
    classification_metrics,
    clustering_quality,
    efficiency_summary,
    event_reference_integrity,
    evidence_package_integrity,
    rca_evaluation_metrics,
)
from evaluation.pipeline_adapter import evaluate_fixture_with_adapter
from evaluation.schemas import (
    IncidentCase,
    IncidentInput,
    IncidentPrediction,
    RCADatasetFixture,
    SplitName,
    TokenUsageRecord,
)
from src.evidence import (
    CandidateEvidence,
    EventSnapshot,
    EventStore,
    EvidenceBuilder,
    EvidenceItem,
    EvidenceLink,
    EvidencePackage,
    EvidenceType,
)
from src.log_intelligence import evaluate_events

REPO_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_FIXTURE_PATH = REPO_ROOT / "data" / "synthetic_rca_fixture.json"


# ---------------------------------------------------------------------------
# Clustering & Clustering Baselines
# ---------------------------------------------------------------------------


def test_clustering_mismatched_single_cluster_and_degenerate_all_noise() -> None:
    mismatched = clustering_quality(["A", "A", "B", "B"], ["c1", "c2", "c1", "c2"])
    assert mismatched["adjusted_rand_index"] < 0.0
    assert mismatched["purity"] == pytest.approx(0.5)

    single = clustering_quality(["A", "A", "B", "B"], ["all", "all", "all", "all"])
    assert single["n_clusters"] == 1
    assert single["adjusted_rand_index"] == pytest.approx(0.0)
    assert single["completeness"] == pytest.approx(1.0)
    assert single["purity"] == pytest.approx(0.5)

    all_noise = clustering_quality(["A", "B"], ["noise", "noise"])
    assert all_noise["noise_coverage"] == pytest.approx(0.0)
    assert all_noise["purity_excluding_noise"] is None
    assert all_noise["n_clusters"] == 2


def test_shuffled_clustering_baseline_is_deterministic_with_fixed_seed() -> None:
    line_numbers = [1, 2, 3, 4, 5, 6]
    clusters = ["c1", "c1", "c2", "c2", "c3", "c3"]
    templates = ["t1", "t1", "t2", "t2", "t3", "t3"]
    labels = {1: "A", 2: "A", 3: "B", 4: "B", 5: "C", 6: "C"}

    res1 = evaluate_events(line_numbers, clusters, templates, labels, seed=42)
    res2 = evaluate_events(line_numbers, clusters, templates, labels, seed=42)
    assert res1["baselines"]["shuffled_assignments"] == res2["baselines"]["shuffled_assignments"]
    assert res1["baselines"]["template_identity"]["adjusted_rand_index"] == pytest.approx(1.0)
    assert res1["baselines"]["single_cluster"]["adjusted_rand_index"] == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# RCA & Classification Metrics
# ---------------------------------------------------------------------------


def _make_case(
    case_id: str,
    root_cause: str,
    candidates: list[str] | None = None,
    *,
    split: str = "test",
) -> IncidentCase:
    return IncidentCase(
        case_id=case_id,
        split=split,  # type: ignore[arg-type]
        root_cause_service=root_cause,
        candidate_services=candidates or ["database", "api", "cache", "auth"],
        log_lines=[f"2026-10-11 10:00:00 [ERROR] {root_cause}: failure"],
    )


def test_rca_evaluation_metrics_hand_calculated_mixed_outcomes() -> None:
    cases = [
        _make_case("c1", "database"),  # Top-1 hit -> RR = 1.0
        _make_case("c2", "api"),       # Rank 2 hit -> RR = 0.5
        _make_case("c3", "cache"),     # Wrong Top-1 (ok, not in top 3) -> RR = 0.25
        _make_case("c4", "auth"),      # Empty ranking (ok) -> RR = 0.0
        _make_case("c5", "database"),  # invalid_output -> RR = 0.0
        _make_case("c6", "api"),       # timeout -> RR = 0.0
        _make_case("c7", "cache"),     # error -> RR = 0.0
        _make_case("c8", "auth"),      # missing prediction -> RR = 0.0
    ]
    preds = [
        IncidentPrediction(case_id="c1", status="ok", ranked_services=["database", "api"], cited_event_ids=["e1"], latency_ms=10.0),
        IncidentPrediction(case_id="c2", status="ok", ranked_services=["database", "api", "cache"], cited_event_ids=["e2", "bad_ref"], latency_ms=20.0),
        IncidentPrediction(case_id="c3", status="ok", ranked_services=["database", "api", "auth", "cache"], latency_ms=30.0),
        IncidentPrediction(case_id="c4", status="ok", ranked_services=[], latency_ms=5.0),
        IncidentPrediction(case_id="c5", status="invalid_output", ranked_services=[], latency_ms=1.0, error_message="bad json"),
        IncidentPrediction(case_id="c6", status="timeout", ranked_services=[], latency_ms=100.0, error_message="timed out"),
        IncidentPrediction(case_id="c7", status="error", ranked_services=[], latency_ms=2.0, error_message="api 500"),
    ]
    known_ids = {"c1": {"e1"}, "c2": {"e2"}}

    res = rca_evaluation_metrics(preds, cases, ks=(1, 3), known_event_ids_by_case=known_ids)
    assert res["n_incidents"] == 8
    assert res["n_succeeded"] == 4
    assert res["n_wrong_top1"] == 3  # c2, c3, c4 are status=ok but wrong top-1
    assert res["n_failed"] == 4
    assert res["n_invalid_output"] == 1
    assert res["n_timeout"] == 1
    assert res["n_error"] == 1
    assert res["n_missing"] == 1
    assert res["failed_prediction_rate"] == pytest.approx(4 / 8)
    assert res["invalid_prediction_rate"] == pytest.approx(1 / 8)
    assert res["schema_failure_rate"] == pytest.approx(1 / 8)
    assert res["top_1_accuracy"] == pytest.approx(1 / 8)
    assert res["top_k_accuracy"]["3"] == pytest.approx(2 / 8)
    assert res["mean_reciprocal_rank"] == pytest.approx((1.0 + 0.5 + 0.25) / 8)
    assert res["n_citations_total"] == 3
    assert res["n_invalid_citations"] == 1
    assert res["invalid_citation_rate"] == pytest.approx(1 / 3)


def test_rca_evaluation_metrics_empty_cases_returns_nulls() -> None:
    res = rca_evaluation_metrics([], [])
    assert res["n_incidents"] == 0
    assert res["top_1_accuracy"] is None
    assert res["mean_reciprocal_rank"] is None
    assert res["failed_prediction_rate"] is None
    assert res["invalid_citation_rate"] is None


def test_classification_metrics_zero_division_and_confusion_matrix() -> None:
    # Class 'c' has 0 predictions -> precision=None, recall=0.0, f1=None
    res = classification_metrics(
        ["a", "a", "b", "c"],
        ["a", "b", "b", "a"],
        labels=["a", "b", "c"],
    )
    assert res["n_samples"] == 4
    assert res["accuracy"] == pytest.approx(0.5)
    assert res["per_class"]["c"]["support"] == 1
    assert res["per_class"]["c"]["predicted_count"] == 0
    assert res["per_class"]["c"]["precision"] is None
    assert res["per_class"]["c"]["recall"] == pytest.approx(0.0)
    assert res["per_class"]["c"]["f1"] is None
    assert res["n_classes_undefined_f1"] == 1
    # a: tp=1, fp=1, fn=1 -> p=0.5, r=0.5, f1=0.5
    # b: tp=1, fp=1, fn=0 -> p=0.5, r=1.0, f1=2/3
    assert res["per_class"]["a"]["f1"] == pytest.approx(0.5)
    assert res["per_class"]["b"]["f1"] == pytest.approx(2 / 3)
    assert res["balanced_accuracy"] == pytest.approx((0.5 + 1.0 + 0.0) / 3)
    assert res["confusion_matrix"] == [
        [1, 1, 0],
        [0, 1, 0],
        [1, 0, 0],
    ]

    empty = classification_metrics([], [])
    assert empty["accuracy"] is None
    assert empty["macro_f1"] is None


# ---------------------------------------------------------------------------
# Evidence Metrics
# ---------------------------------------------------------------------------


def test_evidence_package_integrity_empty_missing_and_duplicate_links() -> None:
    empty = evidence_package_integrity([], [])
    assert empty["n_packages_evaluated"] == 0
    assert empty["schema_valid_package_rate"] is None
    assert empty["event_references"]["missing_reference_rate"] is None

    events = [
        {"event_id": "evt_1", "timestamp_iso": "2026-10-11T10:00:00+00:00", "severity": "ERROR", "service": "db", "message": "m1"},
        {"event_id": "evt_2", "timestamp_iso": "2026-10-11T10:00:01+00:00", "severity": "ERROR", "service": "api", "message": "m2"},
    ]
    store = EventStore(events)
    builder = EvidenceBuilder(store)
    link = EvidenceLink(
        source_event_id="evt_1",
        target_event_id="evt_2",
        candidate_event_id="evt_2",
        evidence_type=EvidenceType.TEMPORAL,
        polarity="supporting",
        score=0.9,
        relation="precedes",
    )
    pkg = builder.build_package("inc-1", ["evt_2"], [link, link])
    res = evidence_package_integrity([pkg], {"evt_1", "evt_2"})
    assert res["schema_valid_package_rate"] == 1.0
    assert res["event_references"]["missing_reference_rate"] == 0.0
    assert res["n_duplicate_relationship_occurrences"] == 0

    # Force a duplicate relationship signature with different scores (so CandidateEvidence allows both)
    snap = EventSnapshot(event_id="evt_2", message="m2")
    item_a = EvidenceItem(
        candidate_event_id="evt_2",
        event_id="evt_999",
        source_event_id="evt_2",
        target_event_id="evt_999",
        evidence_type=EvidenceType.TEMPORAL,
        polarity="supporting",
        score=0.5,
        relation="precedes",
    )
    item_b = EvidenceItem(
        candidate_event_id="evt_2",
        event_id="evt_999",
        source_event_id="evt_2",
        target_event_id="evt_999",
        evidence_type=EvidenceType.TEMPORAL,
        polarity="supporting",
        score=0.8,
        relation="precedes",
    )
    dup_pkg = EvidencePackage(
        incident_id="inc-2",
        candidates=(
            CandidateEvidence(
                candidate_event_id="evt_2",
                candidate=snap,
                supporting_events=("evt_999",),
                evidence_items=(item_a, item_b),
                temporal_score=0.8,
            ),
        ),
    )
    dup_res = evidence_package_integrity([dup_pkg], {"evt_2"})
    assert dup_res["n_duplicate_relationship_occurrences"] == 1
    assert dup_res["duplicate_relationship_rate"] == pytest.approx(0.5)
    assert dup_res["event_references"]["missing_reference_rate"] > 0.0


def test_event_reference_integrity_reports_missing_reference_rate() -> None:
    res = event_reference_integrity(["e1", "missing"], ["e1"])
    assert res["valid_event_reference_rate"] == pytest.approx(0.5)
    assert res["missing_reference_rate"] == pytest.approx(0.5)


# ---------------------------------------------------------------------------
# Efficiency Metrics
# ---------------------------------------------------------------------------


def test_efficiency_summary_measured_vs_estimated_and_unavailable() -> None:
    preds_no_tokens = [
        IncidentPrediction(case_id="c1", status="ok", ranked_services=["db"], latency_ms=10.0),
        IncidentPrediction(case_id="c2", status="ok", ranked_services=["api"], latency_ms=30.0),
    ]
    eff_none = efficiency_summary(preds_no_tokens)
    assert eff_none["n_predictions"] == 2
    assert eff_none["end_to_end_latency_ms"]["median_ms"] == pytest.approx(20.0)
    assert eff_none["input_tokens_total"] is None
    assert eff_none["estimated_cost_usd_total"] is None
    assert eff_none["n_llm_calls"] is None

    preds_with_tokens = [
        IncidentPrediction(
            case_id="c1",
            status="ok",
            ranked_services=["db"],
            latency_ms=12.0,
            token_usage=TokenUsageRecord(
                input_tokens=100,
                output_tokens=20,
                total_tokens=120,
                is_estimated=False,
                estimated_cost_usd=0.001,
                pricing_source="provider_2026_10",
            ),
        ),
        IncidentPrediction(
            case_id="c2",
            status="ok",
            ranked_services=["api"],
            latency_ms=18.0,
            token_usage=TokenUsageRecord(
                input_tokens=80,
                output_tokens=10,
                total_tokens=90,
                is_estimated=True,
                estimator_name="char_div_4",
            ),
        ),
    ]
    eff = efficiency_summary(
        preds_with_tokens,
        stage_latencies_ms={"ingest": [2.0, 4.0]},
        n_llm_calls=2,
        retry_count=0,
        error_count=0,
    )
    assert eff["n_measured_token_records"] == 1
    assert eff["n_estimated_token_records"] == 1
    assert eff["input_tokens_total"] == 180
    assert eff["output_tokens_total"] == 30
    assert eff["total_tokens_total"] == 210
    assert eff["n_predictions_with_cost"] == 1
    assert eff["estimated_cost_usd_total"] == pytest.approx(0.001)
    assert eff["pricing_sources"] == ["provider_2026_10"]
    assert eff["stage_latencies_ms"]["ingest"]["mean_ms"] == pytest.approx(3.0)


# ---------------------------------------------------------------------------
# Deterministic RCA Baselines & Blocked LLM Baselines
# ---------------------------------------------------------------------------


def test_deterministic_rca_baselines_on_synthetic_fixture() -> None:
    fixture, audit = load_rca_fixture(SYNTHETIC_FIXTURE_PATH)

    first_err = FirstErrorTimestampBaseline()
    kw_sev = KeywordSeverityHeuristicBaseline()

    res_err = evaluate_fixture_with_adapter(fixture, first_err, run_id="b-err", dataset_sha256=audit.dataset_sha256)
    res_kw = evaluate_fixture_with_adapter(fixture, kw_sev, run_id="b-kw", dataset_sha256=audit.dataset_sha256)

    # In the synthetic fixture, the earliest ERROR belongs to the root_cause_service in all 4 cases
    assert res_err.summary.top_1_accuracy == pytest.approx(1.0)
    assert res_kw.summary.top_1_accuracy == pytest.approx(1.0)

    # Test MajorityServiceBaseline with a clear training majority (api=2, db=1)
    # where candidate_services puts 'db' first to verify frequency beats input order.
    train_cases = [
        _make_case("t1", "api", ["db", "api"], split="train").to_ground_truth(),
        _make_case("t2", "api", ["db", "api"], split="train").to_ground_truth(),
        _make_case("t3", "db", ["db", "api"], split="train").to_ground_truth(),
    ]
    maj = MajorityServiceBaseline(train_cases=train_cases)
    eval_case = _make_case("eval1", "db", ["db", "api"], split="test")
    pred = maj.run_case(eval_case.to_input())
    assert pred.ranked_services == ["api", "db"]
    assert maj.train_case_ids == ("t1", "t2", "t3")
    assert maj.class_counts == {"api": 2, "db": 1}

    # Reject empty, non-train, or IncidentCase inputs to baselines
    with pytest.raises(ValueError, match="non-empty training split"):
        MajorityServiceBaseline(train_cases=[])
    with pytest.raises(ValueError, match="exclusively on split='train'"):
        MajorityServiceBaseline(train_cases=[_make_case("e1", "api", split="test")])
    with pytest.raises(ValueError, match="exclusively on split='train'"):
        MajorityServiceBaseline(train_cases=[_make_case("s1", "api", split="smoke")])
    with pytest.raises(TypeError, match="IncidentInput only"):
        maj.run_case(eval_case)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="IncidentInput only"):
        first_err.run_case(eval_case)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="IncidentInput only"):
        kw_sev.run_case(eval_case)  # type: ignore[arg-type]


def test_pending_llm_baselines_are_explicitly_blocked() -> None:
    # The three B* adapters are implemented and wired through the runner's explicit
    # injection path, so nothing remains pending; unknown ids are still refused.
    assert PENDING_RCA_BASELINES == {}
    for baseline_id in ("B1_direct_llm", "B2_semantic_only_llm", "B3_evidence_grounded_llm"):
        with pytest.raises(ValueError, match="unknown pending baseline"):
            build_pending_rca_baseline(baseline_id)
    with pytest.raises(ValueError, match="unknown pending baseline"):
        build_pending_rca_baseline("nonexistent_llm_baseline")


def test_b2_first_error_timestamp_handles_out_of_order_mixed_iso_and_malformed_logs() -> None:
    b2 = FirstErrorTimestampBaseline()

    # Out-of-order timestamps + fractional seconds + Z vs +00:00 + severity aliases
    out_of_order = IncidentInput(
        case_id="b2_order",
        candidate_services=["api", "db", "cache"],
        log_lines=[
            "2026-10-11T10:05:00Z [ERR] api: late error",
            "2026-10-11T10:00:00.500Z [SEVERE] db: slightly later than db2",
            "2026-10-11T10:00:00+00:00 [CRITICAL] cache: earliest overall",
            "2026-10-11T10:00:01Z [ERROR] db: earlier than api",
        ],
    )
    pred = b2.run_case(out_of_order)
    assert pred.status == "ok"
    assert pred.ranked_services == ["cache", "db", "api"]
    assert len(pred.cited_event_ids) == 2

    # Completely malformed/unparseable logs -> deterministic candidate_services fallback
    malformed = IncidentInput(
        case_id="b2_malformed",
        candidate_services=["cache", "api", "db"],
        log_lines=["not a structured log line at all", "another unparseable line"],
    )
    pred_mal = b2.run_case(malformed)
    assert pred_mal.status == "ok"
    assert pred_mal.ranked_services == ["cache", "api", "db"]
    assert pred_mal.cited_event_ids == []
    assert pred_mal.raw_output["n_parsed_events"] == 0
    assert pred_mal.raw_output["n_parse_failures"] == 2


def test_b3_keyword_severity_handles_aliases_unknown_severity_and_raw_fallback() -> None:
    b3 = KeywordSeverityHeuristicBaseline()

    # Severity alias + unknown severity + JSON line + missing service
    case_input = IncidentInput(
        case_id="b3_mixed",
        candidate_services=["api", "db", "cache"],
        log_lines=[
            '{"timestamp": "2026-10-11T10:00:00Z", "level": "UNKNOWN_LVL", "service": "api", "message": "heartbeat"}',
            '{"timestamp": "2026-10-11T10:00:01Z", "level": "SEVERE", "service": "db", "message": "connection timeout"}',
            '{"timestamp": "2026-10-11T10:00:02Z", "level": "INFO", "message": "missing service field"}',
        ],
    )
    pred = b3.run_case(case_input)
    assert pred.status == "ok"
    assert pred.ranked_services[0] == "db"
    assert pred.raw_output["scores"]["db"] > pred.raw_output["scores"]["api"]
    assert pred.raw_output["scores"]["api"] == 0.0

    # Unparseable logs -> deterministic fallback
    malformed = IncidentInput(
        case_id="b3_malformed",
        candidate_services=["cache", "api", "db"],
        log_lines=["unparseable garbage line"],
    )
    pred_mal = b3.run_case(malformed)
    assert pred_mal.status == "ok"
    assert pred_mal.ranked_services == ["cache", "api", "db"]
    assert pred_mal.cited_event_ids == []


def test_b1_b2_b3_consistent_prediction_contract_and_adapter_scoring() -> None:
    train_cases = [
        _make_case("tr1", "db", ["api", "db", "cache"], split="train"),
        _make_case("tr2", "db", ["api", "db", "cache"], split="train"),
    ]
    eval_cases = [
        _make_case("ev1", "db", ["api", "db", "cache"], split="test"),
        _make_case("ev2", "api", ["api", "db", "cache"], split="test"),
    ]

    fixture = RCADatasetFixture(
        dataset_name="b123-contract",
        dataset_version="1.0",
        source="unit-test",
        license="test",
        is_synthetic=True,
        cases=eval_cases,
    )
    adapters = [
        MajorityServiceBaseline(train_cases=[c.to_ground_truth() for c in train_cases]),
        FirstErrorTimestampBaseline(),
        KeywordSeverityHeuristicBaseline(),
    ]
    for adapter in adapters:
        res = evaluate_fixture_with_adapter(fixture, adapter, run_id=f"run-{adapter.config_snapshot().method_name}")
        assert res.summary.n_incidents == 2
        assert res.summary.n_succeeded == 2
        assert res.summary.n_failed == 0
        for pred in res.predictions:
            assert isinstance(pred, IncidentPrediction)
            assert pred.status == "ok"
            assert len(pred.ranked_services) == 3
            assert pred.latency_ms >= 0.0
