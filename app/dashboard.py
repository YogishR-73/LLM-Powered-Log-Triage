"""Streamlit evaluation dashboard for Member 4 (Evaluation & System).

Launch from repository root:
    streamlit run app/dashboard.py

All charts, tables, and metrics are loaded dynamically from saved artifacts via
``evaluation.dashboard_data.load_dashboard_snapshot``. No results are hardcoded.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from evaluation.dashboard_data import (
    DashboardSnapshot,
    compute_overview_counts,
    filter_experiments,
    load_dashboard_snapshot,
)


def _fmt_metric(value: Any, decimals: int = 4) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, float):
        return f"{value:.{decimals}f}"
    return str(value)


def _render_frozen_bundles(snapshot: DashboardSnapshot) -> None:
    if not snapshot.frozen_bundles:
        return
    st.header("9. Frozen Predictions and Independent Scores")
    predict_tab, score_tab = st.tabs(["Frozen predictions", "Independent scores"])
    for kind, tab in (("prediction", predict_tab), ("score", score_tab)):
        with tab:
            bundles = [bundle for bundle in snapshot.frozen_bundles if bundle.kind == kind]
            if not bundles:
                st.info("No bundles found for this stage.")
            for bundle in bundles:
                with st.expander(bundle.artifact_dir, expanded=len(bundles) == 1):
                    if bundle.payload is None:
                        st.error(bundle.error or "Bundle verification failed")
                        continue
                    st.caption(f"SHA-256 verified for {bundle.n_hashes} artifacts.")
                    payload = bundle.payload
                    dataset_key = "experiment" if kind == "prediction" else "dataset"
                    dataset = payload.get(dataset_key)
                    if isinstance(dataset, dict):
                        st.write({
                            "Dataset": dataset.get("dataset_name"),
                            "Version": dataset.get("dataset_version"),
                            "Split": dataset.get("dataset_split") or dataset.get("split"),
                            "Synthetic": dataset.get("is_synthetic", "Unavailable"),
                            "Source": dataset.get("dataset_source") or dataset.get("source"),
                        })
                    if kind == "prediction":
                        st.write({
                            "Cases": payload.get("n_cases_total"),
                            "Completed": payload.get("n_cases_successful"),
                            "Failed": payload.get("n_cases_failed"),
                            "Abstained": payload.get("n_cases_abstained"),
                        })
                        st.dataframe(pd.DataFrame([
                            {
                                "Case ID": case.get("case_id"),
                                "Status": case.get("status"),
                                "Outcome": case.get("prediction_outcome"),
                                "Ranked services": case.get("ranked_service_names"),
                                "Candidate services": case.get("candidate_service_names"),
                            }
                            for case in payload["cases"] if isinstance(case, dict)
                        ]))
                    else:
                        if bundle.source_prediction:
                            st.caption(f"Source prediction checksums match {bundle.source_prediction}.")
                        else:
                            st.caption("Source predictions are unavailable for cross-checking in this artifact root.")
                        st.write({
                            "Benchmark": payload.get("benchmark"),
                            "Cases": payload.get("n_cases"),
                            "Prediction failures": payload.get("n_prediction_cases_failed"),
                            "Prediction abstentions": payload.get("n_prediction_cases_abstained"),
                            "Candidate-pool coverage": payload.get("faulty_service_candidate_coverage"),
                            "Service ranking metrics": payload.get("service_ranking_metrics"),
                            "Event ranking metrics": payload.get("event_ranking_metrics"),
                        })


def render_dashboard(artifact_root: str | Path | None = None) -> None:
    st.set_page_config(
        page_title="LLM Log Triage — Evaluation Dashboard",
        layout="wide",
    )

    default_root = str(artifact_root or os.environ.get("TRIAGE_ARTIFACT_ROOT", "artifacts"))
    with st.sidebar:
        st.header("Controls")
        selected_root = st.text_input("Artifact root", value=default_root)
        if st.button("Refresh artifacts"):
            st.rerun()

    snapshot: DashboardSnapshot = load_dashboard_snapshot(selected_root)
    overview = compute_overview_counts(snapshot)

    st.title("LLM-Powered Log Triage — Evaluation & System Dashboard")
    st.caption(f"Artifact root: `{snapshot.artifact_root}`")

    if snapshot.dataset_classification in {"synthetic", "mixed"}:
        st.warning(
            "**SYNTHETIC / DEMO ONLY — NOT A REAL-WORLD BENCHMARK.** "
            "Discovered artifacts include synthetic fixtures and/or synthetic performance inputs."
        )
    elif snapshot.dataset_classification == "none":
        st.info("No evaluation artifacts discovered under the configured artifact root.")

    if snapshot.warnings:
        for w in snapshot.warnings:
            st.warning(w)

    # ------------------------------------------------------------------
    # 1. Overview
    # ------------------------------------------------------------------
    st.header("1. Overview")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total Experiments", overview["total_experiments"])
    c2.metric("Completed", overview["completed"])
    c3.metric("Partial Failure", overview["partial_failure"])
    c4.metric("Failed / Corrupted", overview["failed"] + overview["corrupted_or_incomplete"])
    c5.metric("Dataset Type", overview["dataset_classification"].upper())

    c6, c7, c8, c9 = st.columns(4)
    c6.metric("Registered RCA Baselines", len(snapshot.registered_rca_baselines))
    c7.metric("Registered Ablations", len(snapshot.registered_ablations))
    if snapshot.robustness_bundles:
        latest_rob = snapshot.robustness_bundles[-1]
        c8.metric("Robustness Passed", f"{latest_rob.n_passed}/{latest_rob.n_scenarios}")
    else:
        c8.metric("Robustness Passed", "Unavailable")
    llm_label = "Blocked"
    if snapshot.llm_status:
        if snapshot.llm_status.llm_available:
            llm_label = "Available"
        elif snapshot.llm_status.core_components_exist:
            llm_label = "Pending Adapter"
    c9.metric("LLM Baselines", llm_label)

    st.subheader("Evaluation Case & Failure Overview")
    ec1, ec2, ec3, ec4, ec5, ec6, ec7 = st.columns(7)
    ec1.metric("Total Cases", _fmt_metric(overview.get("total_eval_cases"), decimals=0))
    ec2.metric("Pred Succeeded", _fmt_metric(overview.get("total_predictions_succeeded"), decimals=0))
    ec3.metric("Pred Failed", _fmt_metric(overview.get("total_predictions_failed"), decimals=0))
    ec4.metric("Cases Scored", _fmt_metric(overview.get("total_cases_scored"), decimals=0))
    ec5.metric("Scoring Failed", _fmt_metric(overview.get("total_scoring_failures"), decimals=0))
    succ_rate = overview.get("overall_prediction_success_rate")
    fail_rate = overview.get("overall_prediction_failure_rate")
    ec6.metric("Pred Success Rate", f"{succ_rate * 100:.1f}%" if succ_rate is not None else "N/A")
    ec7.metric("Pred Failure Rate", f"{fail_rate * 100:.1f}%" if fail_rate is not None else "N/A")
    st.caption(
        "Denominators: Prediction Success/Failure Rates divide by total intended evaluation cases (`n_incidents`). "
        "RCA Top-1/Top-3/MRR divide by scored cases (`n_scored`, where failed predictions with valid ground truth score 0.0). "
        "Scoring failures and missing ground truth are tracked separately in `n_scoring_failed`."
    )

    # ------------------------------------------------------------------
    # 2. Baseline Comparison
    # ------------------------------------------------------------------
    st.header("2. Baseline Comparison")
    rca_runs = [e for e in snapshot.experiments if e.run_kind == "baseline"]
    if rca_runs:
        rows = []
        for e in rca_runs:
            rca = e.metrics.get("rca_metrics", {})
            rows.append({
                "Experiment ID": e.experiment_id,
                "Baseline": e.target_name,
                "Status": e.status,
                "Dataset": e.dataset_name or "unknown",
                "Synthetic?": e.is_synthetic,
                "Cases": rca.get("n_incidents"),
                "Succeeded": rca.get("n_succeeded"),
                "Failed": rca.get("n_failed"),
                "Scored": rca.get("n_scored"),
                "Scoring Failed": rca.get("n_scoring_failed"),
                "Pred Success Rate": rca.get("prediction_success_rate"),
                "Pred Failure Rate": rca.get("prediction_failure_rate"),
                "Top-1": rca.get("top_1_accuracy"),
                "Top-3": (rca.get("top_k_accuracy") or {}).get("3"),
                "MRR": rca.get("mean_reciprocal_rank"),
            })
        df_rca = pd.DataFrame(rows)
        st.dataframe(df_rca, use_container_width=True)
        plot_df = df_rca.dropna(subset=["Top-1", "MRR"])
        if not plot_df.empty:
            melted = plot_df.melt(
                id_vars=["Experiment ID", "Baseline"],
                value_vars=["Top-1", "MRR"],
                var_name="Metric",
                value_name="Score",
            )
            fig = px.bar(
                melted,
                x="Experiment ID",
                y="Score",
                color="Metric",
                barmode="group",
                title="Executed RCA Baseline Comparison (Synthetic/Evaluated Runs)",
            )
            st.plotly_chart(fig, use_container_width=True)
        rate_df = df_rca.dropna(subset=["Pred Success Rate", "Pred Failure Rate"])
        if not rate_df.empty:
            melted_rates = rate_df.melt(
                id_vars=["Experiment ID", "Baseline"],
                value_vars=["Pred Success Rate", "Pred Failure Rate"],
                var_name="Rate",
                value_name="Value",
            )
            fig_rates = px.bar(
                melted_rates,
                x="Experiment ID",
                y="Value",
                color="Rate",
                barmode="group",
                title="Prediction Success vs. Failure Rate (Denominator = Total Intended Cases)",
            )
            st.plotly_chart(fig_rates, use_container_width=True)
    else:
        st.info("No executed RCA baseline runs found. Registered baselines: " + ", ".join(snapshot.registered_rca_baselines))

    st.subheader("Clustering Pipeline Runs")
    pipe_runs = [e for e in snapshot.experiments if e.run_kind == "pipeline"]
    if pipe_runs:
        st.dataframe(
            pd.DataFrame([
                {
                    "Experiment ID": e.experiment_id,
                    "Status": e.status,
                    "Dataset": e.dataset_name,
                    "Events": e.metrics.get("n_events"),
                    "Parse Failures": e.metrics.get("n_failures"),
                    "Clusters": e.metrics.get("n_clusters"),
                    "Wall Time (ms)": e.metrics.get("wall_time_ms"),
                    "Supervised ARI": (
                        (e.metrics.get("clustering_evaluation") or {})
                        .get("clustering", {})
                        .get("adjusted_rand_index")
                    ),
                }
                for e in pipe_runs
            ]),
            use_container_width=True,
        )
    else:
        st.info("No clustering pipeline runs found.")

    # ------------------------------------------------------------------
    # 3. Ablation Study
    # ------------------------------------------------------------------
    st.header("3. Ablation Study")
    ablation_runs = [e for e in snapshot.experiments if e.run_kind == "ablation"]
    if ablation_runs:
        ab_rows = []
        for e in ablation_runs:
            diff = e.ablation_diff or {}
            rca = e.metrics.get("rca_metrics", {})
            ab_rows.append({
                "Experiment ID": e.experiment_id,
                "Ablation": e.target_name,
                "Changed Parameter": diff.get("changed_parameter"),
                "Default": str(diff.get("default_value")),
                "Ablated": str(diff.get("ablated_value")),
                "Status": e.status,
                "Top-1": rca.get("top_1_accuracy"),
                "MRR": rca.get("mean_reciprocal_rank"),
                "Clusters": e.metrics.get("n_clusters"),
                "Source": e.artifact_dir,
            })
        st.dataframe(pd.DataFrame(ab_rows), use_container_width=True)
    else:
        st.info(
            "No executed ablation runs discovered yet. Registered ablations: "
            + ", ".join(snapshot.registered_ablations)
        )

    # ------------------------------------------------------------------
    # 4. Robustness Evaluation
    # ------------------------------------------------------------------
    st.header("4. Robustness Evaluation")
    if snapshot.robustness_bundles:
        rb = snapshot.robustness_bundles[-1]
        r1, r2, r3, r4, r5 = st.columns(5)
        r1.metric("Total Scenarios", rb.n_scenarios)
        r2.metric("Passed", rb.n_passed)
        r3.metric("Failed", rb.n_failed)
        r4.metric("Errors", rb.n_error)
        r5.metric("Success Rate", f"{rb.success_rate * 100:.1f}%" if rb.success_rate is not None else "N/A")

        if rb.error_message:
            st.error(rb.error_message)
        elif rb.scenarios:
            st.dataframe(
                pd.DataFrame([
                    {
                        "Scenario ID": s.get("scenario_id"),
                        "Name": s.get("name"),
                        "Category": s.get("category"),
                        "Status": s.get("status"),
                        "Input Records": s.get("n_input_records"),
                        "Processed": s.get("n_processed_records"),
                        "Parse Failures": s.get("n_parse_failures"),
                        "Latency (ms)": s.get("latency_ms"),
                    }
                    for s in rb.scenarios
                ]),
                use_container_width=True,
            )
            selected_sc_id = st.selectbox(
                "Inspect robustness scenario",
                options=[s.get("scenario_id") for s in rb.scenarios],
            )
            chosen_sc = next((s for s in rb.scenarios if s.get("scenario_id") == selected_sc_id), None)
            if chosen_sc:
                with st.expander("Scenario details", expanded=False):
                    st.json(chosen_sc)
    else:
        st.info("No Phase 4 robustness bundles found.")

    # ------------------------------------------------------------------
    # 5. Performance & Scalability
    # ------------------------------------------------------------------
    st.header("5. Performance & Scalability")
    if snapshot.performance_bundles:
        pb = snapshot.performance_bundles[-1]
        if pb.error_message:
            st.error(pb.error_message)
        else:
            if pb.repeated_benchmark:
                tot = pb.repeated_benchmark.get("total_ms_stats", {})
                warm = tot.get("warm_summary_ms", {})
                p1, p2, p3, p4, p5 = st.columns(5)
                p1.metric("Cold Start (ms)", _fmt_metric(tot.get("cold_start_ms")))
                p2.metric("Warm Median (ms)", _fmt_metric(warm.get("median_ms")))
                p3.metric("Mean (ms)", _fmt_metric(tot.get("mean_ms")))
                p4.metric("Min (ms)", _fmt_metric(tot.get("min_ms")))
                p5.metric("Max (ms)", _fmt_metric(tot.get("max_ms")))
                if tot.get("p95_note"):
                    st.caption(tot["p95_note"])

            if pb.scale_benchmark:
                scale_rows = [
                    {
                        "Events": r.get("n_events"),
                        "Input Bytes": r.get("input_bytes"),
                        "Total (ms)": (r.get("timing_ms") or {}).get("total_ms"),
                        "Ingest (ms)": (r.get("timing_ms") or {}).get("ingest_ms"),
                        "Cluster (ms)": (r.get("timing_ms") or {}).get("cluster_ms"),
                        "Events/sec": (r.get("throughput") or {}).get("events_per_second"),
                        "Bytes/sec": (r.get("throughput") or {}).get("bytes_per_second"),
                        "Parse Events/sec": (r.get("throughput") or {}).get("parsing_events_per_second"),
                        "Python Heap Peak (KB, tracemalloc)": (r.get("memory_python_heap") or {}).get("peak_kb"),
                    }
                    for r in pb.scale_benchmark
                    if r.get("status") == "completed"
                ]
                df_scale = pd.DataFrame(scale_rows)
                st.dataframe(df_scale, use_container_width=True)
                if not df_scale.empty:
                    col_left, col_right = st.columns(2)
                    with col_left:
                        fig_time = px.line(
                            df_scale,
                            x="Events",
                            y="Total (ms)",
                            markers=True,
                            title="Runtime (ms) vs. Input Event Count",
                        )
                        st.plotly_chart(fig_time, use_container_width=True)
                    with col_right:
                        fig_mem = px.line(
                            df_scale,
                            x="Events",
                            y="Python Heap Peak (KB, tracemalloc)",
                            markers=True,
                            title="Python Heap Peak (KB via tracemalloc, not OS RSS) vs. Events",
                        )
                        st.plotly_chart(fig_mem, use_container_width=True)
    else:
        st.info("No Phase 4 performance bundles found.")

    # ------------------------------------------------------------------
    # 6. Experiment History
    # ------------------------------------------------------------------
    st.header("6. Experiment History")
    f1, f2, f3, f4 = st.columns(4)
    statuses = ["all"] + sorted({e.status for e in snapshot.experiments})
    kinds = ["all"] + sorted({e.run_kind for e in snapshot.experiments})
    ds_types = ["all"] + sorted({e.dataset_type for e in snapshot.experiments})
    sel_status = f1.selectbox("Status", statuses)
    sel_kind = f2.selectbox("Run Kind", kinds)
    sel_ds = f3.selectbox("Dataset Type", ds_types)
    search_q = f4.text_input("Search ID / Name", value="")

    filtered = filter_experiments(
        snapshot.experiments,
        status=sel_status,
        run_kind=sel_kind,
        dataset_type=sel_ds,
        search_id=search_q,
    )
    if filtered:
        st.dataframe(
            pd.DataFrame([
                {
                    "Experiment ID": e.experiment_id,
                    "Kind": e.run_kind,
                    "Target": e.target_name,
                    "Status": e.status,
                    "Dataset": e.dataset_name or "unknown",
                    "Type": e.dataset_type,
                    "Started (UTC)": e.started_at_utc,
                    "Artifact Dir": e.artifact_dir,
                }
                for e in filtered
            ]),
            use_container_width=True,
        )
        chosen_id = st.selectbox("Inspect experiment", options=[e.experiment_id for e in filtered])
        chosen_exp = next((e for e in filtered if e.experiment_id == chosen_id), None)
        if chosen_exp:
            if chosen_exp.case_load_warning:
                st.warning(chosen_exp.case_load_warning)
            if chosen_exp.case_outcomes:
                st.subheader(f"Per-Case Results — {chosen_exp.experiment_id}")
                st.dataframe(
                    pd.DataFrame([
                        {
                            "Case ID": c.get("case_id"),
                            "Status": c.get("status"),
                            "Top-1 Service": c.get("top_1_service"),
                            "Ranked Services": ", ".join(c.get("ranked_services") or []),
                            "Error Type": c.get("error_type"),
                            "Error Message": c.get("error_message"),
                            "Scoring Status": c.get("scoring_status"),
                            "Latency (ms)": c.get("latency_ms"),
                        }
                        for c in chosen_exp.case_outcomes
                    ]),
                    use_container_width=True,
                )
            with st.expander("Experiment details & manifest", expanded=False):
                st.json({
                    "experiment_id": chosen_exp.experiment_id,
                    "status": chosen_exp.status,
                    "error_message": chosen_exp.error_message,
                    "metrics": chosen_exp.metrics,
                    "ablation_diff": chosen_exp.ablation_diff,
                })
    else:
        st.info("No experiments match the selected filters.")

    # ------------------------------------------------------------------
    # 7. Artifact Integrity
    # ------------------------------------------------------------------
    st.header("7. Artifact Integrity (SHA-256 Verification)")
    if snapshot.experiments:
        ver_rows = []
        for e in snapshot.experiments:
            v = e.verification or {}
            ver_rows.append({
                "Experiment ID": e.experiment_id,
                "Verified OK": v.get("ok"),
                "Hashes Checked": v.get("n_hashes_checked"),
                "Hashes OK": v.get("n_hashes_ok"),
                "Failures": v.get("n_hash_failures"),
                "Error": v.get("error"),
            })
        st.dataframe(pd.DataFrame(ver_rows), use_container_width=True)
    else:
        st.info("No experiments available to verify.")

    # ------------------------------------------------------------------
    # 8. Dataset Provenance & LLM Availability
    # ------------------------------------------------------------------
    st.header("8. Dataset Provenance & LLM Availability")
    if snapshot.llm_status:
        if snapshot.llm_status.llm_available:
            st.success("Member 3 core APIs and Member 4 LLM adapters are integrated.")
        elif snapshot.llm_status.core_components_exist:
            st.info(
                "Member 3 core APIs (`src/llm`, `src/retrieval`, `src/verification`, `src/rca`, `src/pipeline`) "
                "are present; Member 4 LLM baseline/ablation adapters are **pending implementation**."
            )
        else:
            st.warning(
                "LLM RCA baselines (`B1_direct_llm`, `B2_semantic_only_llm`, `B3_evidence_grounded_llm`) "
                "are **BLOCKED** pending core Member 3 APIs."
            )
        capability_rows = snapshot.llm_status.capabilities or snapshot.llm_status.blocked_baselines
        st.dataframe(pd.DataFrame(capability_rows), use_container_width=True)

    _render_frozen_bundles(snapshot)


if __name__ == "__main__":
    render_dashboard()
