# Phase 6 — Final Integration, Reproducibility, Verification & Release

**Owner:** Member 4 — Evaluation & System
**Date:** 2026-12-03
**Release Status:** **PARTIAL RELEASE (Member 4 Evaluation & System Complete; End-to-End LLM RCA Blocked on Member 3 Modules)**

---

## 1. Repository Module Inventory & Integration Status

| Area / Module | Purpose | Entry Points | Covered By Tests | Integration Status |
|---|---|---|---|---|
| `src/log_intelligence.py`, `src/preprocessing/` | Log ingestion, multi-format parsing, templates, embeddings, clustering | `run_pipeline`, `ingest_lines`, `cluster_events` | `test_log_intelligence.py`, `test_log_preprocessor.py`, `test_logevent_integration.py` | **Operational** |
| `src/graphs/` | Temporal event graph, service dependency graph, propagation features | `TemporalEventGraph`, `ServiceDependencyGraph`, `PropagationAnalyzer` | `test_temporal_graph.py`, `test_dependency_graph.py`, `test_propagation.py`, `test_graph_features.py`, `test_graph_integration.py` | **Operational** (Member 2) |
| `src/evidence/` | Canonical `EventStore`, `EvidenceBuilder`, graph adapter, schemas | `EventStore`, `EvidenceBuilder`, `EvidencePackage` | `test_evidence_builder.py`, `test_graph_adapter.py`, `test_demo_evidence_package.py` | **Operational** (Member 3) |
| `evaluation/` | Schemas, dataset loader, adapter, metrics, baselines, robustness, performance, dashboard data | `evaluation.schemas`, `metrics`, `baselines`, `robustness`, `performance`, `dashboard_data` | `test_evaluation_metrics.py`, `test_phase1..5_*.py` | **Operational** (Member 4) |
| `experiments/` | Pipeline experiment runner, RCA/ablation runner, evidence evaluator, artifact verifier | `experiments.run_experiments`, `rca_experiment_runner`, `evaluate_evidence_package`, `verify_run_artifacts` | `test_experiment_runner.py`, `test_verify_run_artifacts.py`, `test_phase3_*.py` | **Operational** (Member 4) |
| `app/dashboard.py` | Artifact-driven Streamlit + Plotly evaluation dashboard | `streamlit run app/dashboard.py` | `test_phase5_dashboard.py` | **Operational** (Member 4) |
| `src/llm/`, `src/evidence/verifier.py`, `src/ranking/`, `src/timeline/`, `src/pipeline/`, `app/app.py` | LLM hypothesis generation, claim verification, RCA ranking, timeline, unified app | N/A | N/A | **Blocked / Not Implemented** |

---

## 2. End-to-End Smoke Test, Reproducibility & Artifact Integrity

- **Supported End-to-End Smoke Test (Temp Dir):**
  - `src.log_intelligence.run_pipeline` on `data/synthetic_review1_incident.log` -> `10` events, `0` parse failures.
  - `experiments.rca_experiment_runner.run_rca_experiment` (`keyword_severity` on `data/synthetic_rca_fixture.json`) -> `MRR = 1.0`, `verify_experiment_dir` -> `ok: true`.
  - `reproduce_experiment` from saved `config.json` -> `MRR = 1.0`, `verify_experiment_dir` -> `ok: true`.
  - Controlled tamper test on temp copy (`summary.json` modified) -> `verify_experiment_dir` -> `ok: false` (tamper detected).
  - `evaluation.dashboard_data.load_dashboard_snapshot` -> `2` experiments loaded.
  - `run_robustness_suite()` -> `15/15` passed; `measure_pipeline_stages()` -> `12.0843 ms`.
- **Reproducibility Separation Policy:**
  - *Deterministic outputs:* `config.json`, `predictions.jsonl` (for deterministic baselines/seeds), and `rca_metrics` match across repeated runs.
  - *Nondeterministic / runtime-dependent metadata:* `experiment_id`, `started_at_utc`, `finished_at_utc`, `latency_ms`, and `run.log` legitimately differ across runs.
- **Saved Repository Artifact Integrity:**
  - `artifacts/review1_synthetic_smoke/` (`verify_run_artifacts`): `ok: true`, `13/13` hashes OK.
  - `artifacts/experiments/phase3_smoke_keyword_severity/` (`verify_experiment_dir`): `ok: true`, `7/7` hashes OK.
  - `artifacts/experiments/phase3_smoke_repro/` (`verify_experiment_dir`): `ok: true`, `7/7` hashes OK.
  - `artifacts/phase4/phase4_baseline_run/` (`verify_experiment_dir`): `ok: true`, `7/7` hashes OK.

---

## 3. Python 3.12 Compatibility & Dependency Audit

- **Python 3.14.3 (Primary Local Runtime):** Full `compileall` and `pytest -q` (**292 passed, 1 skipped, 1 warning**) pass.
- **Python 3.12.10 (CI Target):**
  - `py -3.12 -m compileall -q src tests examples evaluation experiments app` exited `0`.
  - In the Python 3.12 virtual environment (`.venv312`), `python -m pytest -q` passed: **292 passed, 1 skipped, 1 warning** in **14.68 seconds** (**PASS**). The single warning is a scikit-learn KMeans `ConvergenceWarning` caused by four distinct clusters in test data when five clusters were requested; it did not cause a test failure.
- **Dependencies & Secrets:** All third-party imports used by Member 4 (`pydantic`, `scikit-learn`, `numpy`, `pandas`, `PyYAML`, `streamlit`, `plotly`, `pytest`) are declared in `requirements.txt`. Secret scan found zero hardcoded keys/credentials.

---

## 4. Release Readiness Checklist

| Category | Criterion | Status | Evidence |
|---|---|---|---|
| **Functionality** | Core log processing (`src/log_intelligence.py`) | **PASS** | `run_pipeline` + 292 passing tests |
| **Functionality** | Graph & evidence modules integrate | **PASS** | `src/graphs/`, `src/evidence/`, `test_graph_integration.py` |
| **Functionality** | Deterministic RCA/evaluation paths work | **PASS** | `evaluation/baselines.py`, `pipeline_adapter.py` |
| **Functionality** | Full LLM RCA pipeline (`B1`/`B2`/`B3`) | **BLOCKED** | Missing Member 3 `src/llm/`, `verifier.py`, `rca_ranker.py`, `incident_pipeline.py` |
| **Functionality** | Experiment runner & evaluation dashboard | **PASS** | `rca_experiment_runner.py`, `app/dashboard.py`, `AppTest` |
| **Evaluation** | Baselines, metrics, failure denominators, robustness, performance | **PASS** | Phases 2–4 tests + `15/15` robustness + `phase4_baseline_run` |
| **Reproducibility** | Configs, env metadata, comparison, SHA-256 checksums | **PASS** | `phase3_smoke_repro` + `verify_experiment_dir` |
| **Engineering** | Dependencies declared, no secrets, tests pass | **PASS** | `requirements.txt`, secret scan clean, `292 passed` (Py 3.14.3) |
| **Engineering** | Python 3.12 CI compatibility | **PASS** | `compileall` passes on Python 3.12.10; `.venv312` `python -m pytest -q`: `292 passed, 1 skipped, 1 warning` in `14.68s` |
| **Documentation** | README, Phase 1–6 docs, `AGENTS.md` | **PASS** | `README.md`, `docs/phase1..6_*.md`, `AGENTS.md` |

> **Historical Note:** Sections 1–4 above reflect the repository state and verification run on December 3, 2026. Section 5 below supersedes the December 3 module-availability assessment with the December 5, 2026 repository inventory and re-verification outcomes.

---

## 5. December 5, 2026 — Phase 6 Re-Verification Refresh

- **Branch:** `feature/member4-evaluation-system-pr`
- **Base HEAD:** `ad613a9` (`feat: add multi-case RCAEval benchmark evaluation`)
- **Release Status:** **Partial Research Release** (Member 4 Evaluation Phases 1–5 complete; unified end-to-end LLM RCA and real labelled RCAEval benchmark execution remain pending).

### 5.1 Current Implementation Inventory (2026-12-05)

| Area / Module | Actual Repository State | Status |
|---|---|---|
| `src/log_intelligence.py`, `src/preprocessing/` | Ingestion, parsing, templates, embeddings, clustering | **PASS** |
| `src/graphs/` | Temporal event graph, dependency graph, propagation | **PASS** |
| `src/evidence/` | `EventStore`, `EvidenceBuilder`, graph adapters, schemas | **PASS** |
| `src/llm/`, `src/retrieval/`, `src/verification/evidence_verifier.py`, `src/rca/ranking.py` | Member 3 LLM client, retrieval, verifier, and RCA ranker modules | **PARTIAL** (present in `src/`, not yet wired into Member 4 LLM baselines) |
| `src/pipeline/incident_runner.py`, `src/evaluation/blind_predictions.py` | Incident runner and blind prediction/scoring modules | **PARTIAL** (present, not a complete unified LLM RCA pipeline) |
| `src/timeline/`, `app/app.py` | Timeline generator and main application UI | **BLOCKED** (not present in repository) |
| `evaluation/`, `experiments/`, `app/dashboard.py` | Member 4 Phases 1–5: schemas, B1/B2/B3 baselines, failure metrics, runner, RCAEval loader, dashboard | **PASS** |

### 5.2 Python 3.12 Compilation & Test Outcomes (`.venv312`, Python 3.12.10)

- `.\.venv312\Scripts\python.exe --version`: `Python 3.12.10` (**PASS**)
- `.\.venv312\Scripts\python.exe -m compileall -q src tests examples evaluation experiments app`: exit `0` (**PASS**)
- `.\.venv312\Scripts\python.exe -m pytest -q`: **516 passed, 1 skipped, 1 warning in 17.80s** (**PASS**; single `ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`)

### 5.3 Saved Repository Artifact Verification (2026-12-05)

| Artifact Directory | Verifier | Observed Result | Status |
|---|---|---|---|
| `artifacts/review1_synthetic_smoke` | `experiments.verify_run_artifacts` | `ok: false`, `4/13` hashes OK, `9` hash mismatches (`clusters.json`, `event_clusters.jsonl`, `events.jsonl`, `run_manifest.json`, `templates.json`) | **PARTIAL / MISMATCH** |
| `artifacts/experiments/phase3_smoke_keyword_severity` | `experiments.rca_experiment_runner --verify` | `ok: true`, `7/7` hashes OK | **PASS** |
| `artifacts/experiments/phase3_smoke_repro` | `experiments.rca_experiment_runner --verify` | `ok: true`, `7/7` hashes OK | **PASS** |
| `artifacts/phase4/phase4_baseline_run` | `experiments.rca_experiment_runner --verify` | `ok: true`, `7/7` hashes OK | **PASS** |

### 5.4 Isolated Temp-Dir End-to-End Smoke Checks (2026-12-05)

- **Log ingestion (`src.log_intelligence.run_pipeline` on `data/synthetic_review1_incident.log`):** `n_clusters=8` (**PASS**).
- **Synthetic multi-case B1/B2/B3 (`run_rcaeval_benchmark_experiment`):** `majority_service`, `first_error_timestamp`, and `keyword_severity` all `completed` with `MRR=1.0`, `Top-1=1.0`, and `verify_experiment_dir` `7/7` hashes OK (**PASS**). These `MRR=1.0` and `Top-1=1.0` values are synthetic-fixture results demonstrating execution and metric plumbing, not real RCAEval benchmark performance.
- **Per-case failure accounting:** Simulated `TimeoutError` on 1 of 2 test cases produced `status="partial_failure"`, `n_incidents=2`, `n_succeeded=1`, `n_failed=1`, `prediction_failure_rate=0.5` (**PASS**).
- **Reproducibility (`reproduce_experiment` from `artifacts/experiments/phase3_smoke_keyword_severity/config.json`):** `completed`, `MRR=1.0`, `verify_experiment_dir` `ok=True` (**PASS**).
- **Tamper detection:** Modifying `summary.json` in a temp copy caused `verify_experiment_dir` to return `ok=False`, `n_hash_failures=1` (**PASS**).
- **Dashboard data layer (`load_dashboard_snapshot`):** Loaded all `5` temp experiments (`12` eval cases, `11` succeeded, `1` failed) (**PASS**).

### 5.5 CI, Dependency & Secret Audit

- **CI workflow (`.github/workflows/pr-checks.yml`):** Configured for `ubuntu-latest`, Python `"3.12"`, `pip install -r requirements.txt`, and `PYTHONPATH="$GITHUB_WORKSPACE" python -m pytest -q`. Local verification passed; remote GitHub Actions execution is **NOT RUN** in this local check.
- **Dependencies (`requirements.txt`):** All direct imports used by the current implementation are declared (**PASS**).
- **Secret hygiene:** Regex scan across `src/`, `evaluation/`, `experiments/`, `app/`, `scripts/`, and `docs/` found zero hardcoded API keys or tokens (**PASS**).

### 5.6 Final Release-Readiness Checklist (2026-12-05)

| Category | Criterion | Status |
|---|---|---|
| Core ingestion, graphs, evidence | `src/log_intelligence.py`, `src/graphs/`, `src/evidence/` | **PASS** |
| Member 4 Evaluation Phases 1–5 | Schemas, B1/B2/B3, failure metrics, runner, RCAEval loader, dashboard | **PASS** |
| Python 3.12 compilation & full test suite | `compileall` exit `0`; `516 passed, 1 skipped` | **PASS** |
| Phase 3 & Phase 4 saved artifacts | `phase3_smoke_*` and `phase4_baseline_run` (`7/7` hashes OK) | **PASS** |
| Review 1 historical smoke artifact | `artifacts/review1_synthetic_smoke` (`4/13` hashes OK) | **PARTIAL** |
| Unified LLM RCA & `src/timeline/` / `app/app.py` | Gated in `PENDING_RCA_BASELINES`; `timeline/` & `app.py` absent | **BLOCKED** |
| Real RCAEval / LogHub benchmark evaluation | No real dataset bundled; license not verified locally | **BLOCKED** |
| GitHub Actions remote CI run | Workflow configured for Python 3.12; not executed remotely here | **NOT RUN** |

## 6. December 9, 2026 — Member 4 Offline Closeout

Verified locally on `feature/member4-evaluation-system-pr` at base `235ef5b`, using Python 3.12.10. This section records the current integration and results.

### Delivery status

| Area | Current status |
|---|---|
| Evaluation protocol, schemas and metrics | Implemented. The [research protocol](research_protocol.md) separates ingestion, label-dependent clustering, RCA, evidence quality, and efficiency. Ranking metrics retain failures in the denominator. |
| Deterministic RCA and clustering | All three RCA baselines executed. Four offline clustering configurations executed. External clustering scores and their three reference partitions require independent event labels. |
| B1/B2/B3 and live smoke infrastructure | Implemented with injected dependencies and covered by fake-client integration tests. Both capability registries are empty. Real provider verification and LLM benchmarking are deferred. |
| Ablations | Two heuristic removals and three pipeline changes executed against their references. The sentence-transformer variant requires local model weights. LLM component ablations remain pending implementation and evaluation. |
| Robustness and efficiency | Existing synthetic scenario and performance bundles executed. Phase 4 now records provider telemetry as `not_measured_offline`. |
| RCAEval and LogHub | Prepared multi-case RCAEval loading, split validation, bundle checksums and deterministic evaluation are implemented. The log runner supports raw LogHub data and optional line-aligned independent labels. No genuine datasets were found in the checkout or adjacent project data directories. |
| Dashboard, reproducibility and release | The local dashboard rendered the new bundles. The checksummed runner configs, commands below, and current verification results support offline reproduction. The existing PR workflow covers the offline pytest suite. Remote CI was not exercised. |

### Synthetic results

All runs in this section use repository-authored synthetic data. The original RCA fixture is version `1.0.0` with four authored service labels. The original log fixture has ten project-format lines and no independent clustering labels. The derived RCA fixture preserves each case and label. It assigns `syn_inc_001` and `syn_inc_002` to train and `syn_inc_003` and `syn_inc_004` to test by fixed source order. All runs use seed 0.

| Comparison | Cases per method | Top-1 | Recall@3 | MRR | Failed |
|---|---:|---:|---:|---:|---:|
| Original smoke fixture, first error and keyword/severity | 4 | 1.00 | 1.00 | 1.00 | 0 |
| Derived test split, majority service, first error and keyword/severity | 2 | 1.00 | 1.00 | 1.00 | 0 |
| Original smoke fixture, full heuristic, no keywords and no severity | 4 | 1.00 | 1.00 | 1.00 | 0 |

The majority baseline had zero training counts for every held-out candidate. Candidate order broke both ties and placed the authored root cause first. The fixtures are too small and easy to distinguish the methods or isolate quality effects from either heuristic removal. A saved keyword/severity config reproduced the same RCA metrics.

The raw-log run and each pipeline ablation parsed 10 events with zero parse failures. Template-text agglomerative clustering and raw-message agglomerative clustering each produced 8 clusters. DBSCAN produced 1 and k-means produced 4. Cluster counts describe output shape. Quality scores require independent labels.

The robustness suite passed 15 of 15 scenarios with zero failures or errors. In five repeated 10-line performance samples, the first timed sample was 226.49 ms and the median of four subsequent samples was 4.63 ms. With five samples, the nearest-rank p95 equals the maximum, 226.49 ms. Separate traced-heap scale runs processed 10, 100 and 1,000 generated events in 14.77, 38.11 and 175.13 ms. These are local in-process measurements. Deterministic RCA recorded latency samples and null provider tokens and costs.

Input SHA-256 values in the execution checkout:

| Input | SHA-256 |
|---|---|
| `data/synthetic_rca_fixture.json` | `71168df25311fb02bc5c77a5b89107ed6b617f1f21d7adc858e4ab9871053b4a` |
| `data/synthetic_review1_incident.log` | `63ef0eaf36e865afb11b4a50ae089774852cbd8ccfbd470f44d92aa044b02841` |
| Derived `synthetic_rca_train_test.json` | `af49c42c0da3a2e9e8156d2b3f4c05b00278eaf1175f302e34022d960e9b763f` |

### Reproduce offline

From the repository root, use the existing environment or create a Python 3.12 virtual environment and install `requirements.txt`. Use a fresh output root for each execution. The saved configs provide method, split, seed, and input paths. This run used `outputs/member4_closeout_235ef5b`, which Git ignores.

```powershell
$py = '.\.venv312\Scripts\python.exe'
$env:OPENAI_API_KEY = ''
$env:PYTHON_DOTENV_DISABLED = '1'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:HF_DATASETS_OFFLINE = '1'
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$root = "outputs/member4_closeout_$([guid]::NewGuid().ToString('N').Substring(0, 8))"
$env:MEMBER4_OUTPUT_ROOT = $root
@'
import json
import os
from pathlib import Path

root = Path(os.environ["MEMBER4_OUTPUT_ROOT"])
root.mkdir(parents=True)
source = Path("data/synthetic_rca_fixture.json")
fixture = json.loads(source.read_bytes())
fixture["dataset_name"] += "-closeout-split"
fixture["dataset_version"] = "1.0.0-closeout"
fixture["source"] = "data/synthetic_rca_fixture.json, fixed positional split at 235ef5b"
for index, case in enumerate(fixture["cases"]):
    case["split"] = "train" if index < 2 else "test"
(root / "synthetic_rca_train_test.json").write_text(
    json.dumps(fixture, indent=2) + "\n", encoding="utf-8"
)
'@ | & $py -

$fixture = 'data/synthetic_rca_fixture.json'
$log = 'data/synthetic_review1_incident.log'
foreach ($method in @('first_error_timestamp', 'keyword_severity')) {
    & $py -m experiments.rca_experiment_runner --baseline $method --dataset $fixture --split smoke --seed 0 --out-root "$root/experiments" --experiment-id "smoke_$method"
}
& $py -m experiments.rca_experiment_runner --suite --dataset "$root/synthetic_rca_train_test.json" --split test --seed 0 --out-root "$root/experiments"
& $py -m experiments.rca_experiment_runner --ablation-suite rca --dataset $fixture --split smoke --seed 0 --out-root "$root/experiments"
foreach ($variant in @('pipeline_default', 'pipeline_ablate_raw_message', 'pipeline_ablate_dbscan', 'pipeline_ablate_kmeans')) {
    & $py -m experiments.rca_experiment_runner --ablation $variant --dataset $log --seed 0 --out-root "$root/experiments"
}
& $py -m experiments.rca_experiment_runner --reproduce "$root/experiments/smoke_keyword_severity/config.json" --out-root "$root/experiments"
& $py -m experiments.run_experiments --input $log --out "$root/review1_synthetic_pipeline" --dataset-name synthetic-review1-closeout --dataset-version 1.0 --dataset-source "repository-local:$log" --dataset-license 'Project-authored synthetic demonstration' --dataset-split smoke
& $py -c "import os; from pathlib import Path; from evaluation.performance import save_phase4_bundle; save_phase4_bundle(out_root=Path(os.environ['MEMBER4_OUTPUT_ROOT']) / 'phase4', run_id='synthetic_robustness_perf', scale_sizes=(10, 100, 1000), repeats=5)"
Get-ChildItem "$root/experiments", "$root/phase4" -Directory | ForEach-Object {
    & $py -m experiments.rca_experiment_runner --verify $_.FullName
}
& $py -m experiments.verify_run_artifacts --run-dir "$root/review1_synthetic_pipeline"
$env:TRIAGE_ARTIFACT_ROOT = $root
& $py -m streamlit run app/dashboard.py
```

### Integrity and test evidence

- All 15 generated bundles passed 131 checksum checks. The dashboard loaded all 15 bundles, including one robustness and one performance bundle, and Streamlit AppTest rendered without exceptions. It emitted existing layout deprecation notices.
- The RCA verifier checks the manifest version, run kind, status, required artifact coverage, and agreement between both outer checksum maps and the inventory. It compares the verified summary status to the manifest. For a pipeline bundle, it also reconciles each artifact and digest in the verified nested run manifest with the outer pipeline inventory. A pipeline payload omitted from both outer checksum maps still fails verification when the nested manifest declares it. RCA-only bundles and standalone historical pipeline runs retain their existing format contracts.
- Existing local samples also verified at 13/13 for the Review 1 raw pipeline and 7/7 each for both Phase 3 samples and the Phase 4 sample. Those counts describe this checkout with its local historical run logs.
- Final verification rejected the original missing-`events.jsonl` reproduction with verifier exit 1. The focused runner, performance and dashboard tests exited 0 with 36 passed. Compilation of `evaluation experiments tests scripts app src` exited 0. Full pytest exited 0 with 789 passed, one HDFS sample skip and one existing sklearn convergence warning. `git diff --check` exited 0.

### Deferred execution

1. Obtain an approved RCAEval release and record its exact identity, terms, file hashes and sensitive-data review. Prepare the directory described in the [RCAEval guide](phase5_rcaeval_benchmark.md). Call `run_rcaeval_benchmark_experiment(dataset_dir, target_name=method, split="test", seed=42, out_root=...)` for each deterministic method. Verify each bundle and report denominators, failures, and grouped split metadata. For an approved LogHub release, use the log-runner command above with its actual input and provenance. Supply `--labels` and the correct column arguments only when independent labels and line alignment have been established.
2. When provider access and a budget are available, authorize the model and encoder setup for the smoke fixture. Run `scripts/smoke_llm_provider.py` first as preflight for each adapter with the selected `--model`. Use B1 `--max-calls 2`, B2 `--with-encoder --max-calls 2`, and B3 `--with-encoder --dependency-edge checkout=database --dependency-edge gateway=auth --max-calls 4`. Review the plan, then add `--allow-live-api` to the authorized invocation. Review the resulting report, checksum verification, retry/accounting coverage and safety scan. Successful verified live evidence is required for a later smoke-capability change.
3. For the labelled LLM evaluation, load the frozen RCAEval bundle with `load_rcaeval_benchmark_dir`, serialize the resulting fixture, and use `build_rcaeval_experiment_config` to retain its audit and split metadata. Invoke `run_rca_experiment` with that config and explicit `LLMAdapterInjection` for each method. Keep the same cases and candidate space, record provider/model/prompt, decoding and retrieval settings, report failure and cost coverage, and verify each output bundle. Benchmark-capability updates require that separate evaluation evidence. LLM component ablations still require explicit variant definitions before a controlled comparison.

### Frozen comparison and dashboard follow-up

For a physically separate label source, keep dataset metadata and prediction inputs in the usual fixture structure, with `case_id`, `split`, `candidate_services`, and `log_lines` per held-out case. Keep training labels in training rows for trainable baselines. Supply a separate JSON array with `case_id`, `split`, and `root_cause_service` per held-out case, with optional `root_cause_event_id`, `fault_type`, and `description`.

```powershell
.\.venv312\Scripts\python.exe -m experiments.rca_experiment_runner --suite --dataset inputs.json --held-out-labels labels.json --split test --out-root outputs/frozen_comparison
```

The runner writes `predictions.json`, `predictions.jsonl`, and `prediction_manifest.json`, verifies their hashes, and scores the verified predictions against the exact held-out case IDs and splits. The scoring phase records the label digest and writes `evaluation.json`. Legacy combined fixtures share a JSON file with their labels. They retain compatibility through prediction-only projection first and labelled fixture validation after verification. Use separate files when the prediction stage must leave the held-out label source unopened.

Point `TRIAGE_ARTIFACT_ROOT` at the parent of the Member 3 prediction and scoring directories. The dashboard verifies and displays prediction outcomes separately from service and event scores, candidate coverage, and benchmark provenance. It cross-checks the source prediction digests when that bundle is available.
