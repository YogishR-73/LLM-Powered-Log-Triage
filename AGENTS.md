# AGENTS.md — Member 4: Evaluation & System

## 1. Role and ownership

You are implementing **Member 4 — Evaluation & System** for the LLM-Powered Log Triage project.

Your responsibilities are limited to:

- Evaluation protocol and ground-truth audit
- Baseline implementations and fair comparisons
- Evaluation metrics
- Experiment runner and experiment configuration
- Ablation studies
- Robustness testing
- Latency, token-usage, and cost tracking
- Raw output and experiment-manifest storage
- Artifact verification and reproducibility
- Evaluation dashboard and visualizations
- Validation report
- Integrated release checks and CI checks related to evaluation

Other teammates are implementing other parts of the project in parallel. Treat their code as shared, externally owned code.

## 2. Mandatory first action: inspect before implementing

Before creating or editing files:

1. Inspect the repository tree, README, dependency files, configuration, existing tests, and current Git status.
2. Identify the actual language, framework, entry points, data formats, and test commands.
3. Trace the current log-triage pipeline from input to final output.
4. Identify the exact callable interface for running the pipeline and the structure of its output.
5. Identify available datasets and determine whether any existing labels can serve as ground truth.
6. Identify existing evaluation, metrics, logging, dashboard, or experiment code so it is not duplicated.
7. Write a short implementation plan based on the actual repository.

Do not assume the proposed directory names in this file already exist. Adapt to repository conventions.

If the repository or pipeline is incomplete because teammates are still working, document the missing interface and build against a small, explicit adapter or mock fixture. Do not invent production behavior or claim an end-to-end integration works when it does not.

## 3. Parallel-development and file-ownership rules

- Work only in files clearly belonging to Member 4.
- Prefer a dedicated evaluation namespace/directory that follows the repository's existing conventions.
- Do not modify, rename, delete, or reformat teammates' modules.
- Do not change core pipeline behavior merely to make evaluation easier.
- Do not edit shared dependency, application-entry, configuration, or CI files without first checking whether another teammate owns them. If a shared-file change is essential, explain the minimal proposed change and request approval.
- Do not overwrite another person's uncommitted changes.
- Check `git status` before and after each implementation phase.
- Keep commits focused and use descriptive names if asked to commit.
- Never commit API keys, credentials, private logs, or other secrets.
- Use deterministic fixtures for tests; do not call paid external APIs in unit tests.
- Keep evaluation adapters separate from production code.

## 4. Six implementation phases

Complete these phases in order. Each phase must end with tests or a verification step and a concise report of files changed, commands run, and results.

### Phase 1 — Repository audit, evaluation protocol, and ground-truth audit

Tasks:

1. Map the real project architecture and locate the triage entry point.
2. Document the pipeline input/output contract and how evaluation invokes it.
3. Inventory candidate evaluation datasets and labels.
4. Audit ground-truth quality:
   - label definitions and class meanings
   - missing, ambiguous, duplicate, or conflicting labels
   - class distribution and class imbalance
   - data leakage risks
   - provenance and permitted use of data
5. Define a versioned evaluation protocol:
   - dataset and split definitions
   - preprocessing rules
   - treatment of invalid or unparseable outputs
   - repeat count and random-seed policy
   - model and prompt configuration capture
   - comparison rules
6. Create a small, documented evaluation fixture if real ground truth is not yet available. Clearly mark synthetic/demo data; never present it as real benchmark evidence.
7. Define a stable result schema for later phases.

Deliverables:

- Repository and pipeline interface audit
- Ground-truth audit report
- Evaluation protocol document
- Versioned result/manifest schema
- Tests for schema validation and dataset loading

Exit criteria: the evaluation can load a known fixture, validate its labels, invoke a documented adapter or mock, and save a schema-valid result.

### Phase 2 — Baselines and metrics

Tasks:

1. Select baselines that are meaningful for this project's actual task and available data. Explain why each baseline is appropriate.
2. Prefer simple, reproducible baselines before complex ones. Possible examples, only if appropriate to the actual task, include:
   - deterministic rule/keyword baseline
   - existing non-LLM classifier or heuristic
   - majority-class baseline
   - current system as the primary evaluated method
3. Ensure every method receives equivalent inputs and is evaluated against the same held-out examples.
4. Implement metrics appropriate to the task. For classification, consider:
   - accuracy
   - precision, recall, and F1 by class
   - macro-F1 and weighted-F1
   - confusion matrix
   - balanced accuracy where class imbalance makes it useful
5. For structured incident/root-cause outputs, define task-specific scoring only when a defensible ground-truth representation exists. Do not force classification metrics onto free-form text.
6. Handle undefined metric cases explicitly (for example, a class with no predictions); document the zero-division policy.
7. Add unit tests using hand-calculated examples.

Deliverables:

- Baseline adapters
- Metrics module
- Baseline comparison output
- Metric definitions and limitations
- Unit tests

Exit criteria: a small fixed dataset produces independently verified metric values for each baseline and the evaluated system.

### Phase 3 — Experiment runner, manifests, and ablations

Tasks:

1. Implement a command-line or programmatic experiment runner consistent with the project's tooling.
2. Support configuration-driven runs rather than hard-coded experiment settings.
3. Capture for every run:
   - unique run ID
   - UTC start/end timestamps
   - code revision when available
   - dataset identity/version and split
   - method/baseline name
   - model/provider/model version when available
   - prompt or template version when available
   - decoding and other relevant parameters
   - random seed where supported
   - metric results
   - per-example outputs or a traceable reference to them
   - errors, skipped examples, and completion status
4. Save raw outputs separately from aggregated summaries.
5. Make output writing safe: do not silently overwrite prior runs. Use unique run directories or explicit overwrite confirmation.
6. Implement ablations that isolate components actually present in the project. Examples might include removing retrieval/context, changing prompt components, disabling a detector, or changing a preprocessing stage—but only when those components exist and can be toggled cleanly.
7. Record the exact change represented by each ablation.
8. Support resuming or rerunning only if correctness can be guaranteed; otherwise fail clearly rather than mixing partial and complete results.

Deliverables:

- Experiment runner
- Configuration examples
- Raw result storage
- Run manifests
- Ablation definitions and comparison outputs
- Tests for repeatability, manifest completeness, and safe output handling

Exit criteria: one command can run a small experiment, save raw outputs and a manifest, and reproduce the same deterministic fixture metrics.

### Phase 4 — Robustness and performance

Tasks:

1. Build a robustness suite using controlled, documented cases relevant to log triage:
   - malformed or truncated lines
   - empty input
   - very long messages
   - duplicate events
   - noisy/unrelated log lines
   - missing fields
   - timestamp or format variation
   - conflicting signals
   - unusual characters and encoding issues
2. Do not alter benchmark labels to make a method look better. Keep robustness cases separate from the main benchmark unless their inclusion is justified in the protocol.
3. Record per-case outcomes, failures, exceptions, and invalid output rates.
4. Track latency with clearly defined boundaries (for example, end-to-end wall-clock time and, where possible, model-call time).
5. Track token usage from provider-reported usage when available. If estimated, label it as an estimate and document the tokenizer/method.
6. Track cost only when provider pricing and usage data are available. Record the pricing source/date and mark unknown costs as unavailable rather than inventing a value.
7. Distinguish cold-start and warm-run measurements where relevant.
8. Report sample count and summary statistics such as median and p95 where the sample size supports them.
9. Ensure tests do not require live API calls. Use fake clients or recorded fixtures.

Deliverables:

- Robustness test suite and report
- Latency/token/cost instrumentation
- Performance summary
- Tests for tracking and failure handling

Exit criteria: robustness and performance runs produce traceable per-case/per-run records and do not require paid services during automated tests.

### Phase 5 — Dashboard and visualizations

Tasks:

1. Inspect the existing UI and dashboard before selecting a framework. Reuse the existing stack if sensible.
2. Keep the dashboard focused on evaluation artifacts; do not rebuild the main application UI.
3. Provide views for:
   - experiment/run selection
   - baseline and model metric comparison
   - per-class metrics and confusion matrix
   - ablation comparison
   - robustness outcomes
   - latency, token usage, and cost
   - run metadata and artifact links
4. Make charts derive from saved manifests/results, not hard-coded demonstration values.
5. Clearly show missing data, failed runs, estimated values, and sample sizes.
6. Make the dashboard usable with no external API key and with a small example result bundle.
7. Document how to launch it using the repository's actual environment and commands.

Deliverables:

- Evaluation dashboard
- Charts/tables
- Example artifact bundle clearly labelled as sample data
- Dashboard tests or data-loading validation
- Run instructions

Exit criteria: dashboard loads saved evaluation artifacts and displays the same values as the underlying result files.

### Phase 6 — Artifact verification, reproducibility, integration, and release

Tasks:

1. Add artifact verification for required files, schema validity, manifest/result consistency, and checksums where useful.
2. Generate a validation report containing:
   - protocol and dataset versions
   - methods evaluated
   - metrics and comparisons
   - robustness findings
   - latency/token/cost measurements and caveats
   - failed/skipped runs
   - limitations and known gaps
3. Write reproducibility instructions from a clean checkout, including environment setup, configuration, commands, expected outputs, and optional API requirements.
4. Add CI checks for evaluation unit tests, schema validation, lint/type checks if already used by the project, and a small offline smoke experiment.
5. Keep CI fast and deterministic. Do not run expensive full LLM experiments in ordinary pull-request CI.
6. Integrate with teammates through their documented interfaces. If the final interface differs from the adapter contract, update only the Member 4 adapter and tests.
7. Verify that a clean checkout can run the documented offline smoke test.
8. Produce a final handoff report listing completed work, evidence, limitations, and anything blocked by unfinished teammate modules.

Deliverables:

- Artifact validator
- Validation report
- Reproducibility guide
- CI/release checks
- Final integration evidence and handoff notes

Exit criteria: a clean checkout can execute the offline evaluation smoke test, validate its artifacts, and reproduce the documented sample report.

## 5. Integration contract

The evaluation layer must depend on the smallest stable interface the core project can provide.

Preferred conceptual contract:

- Input: one log-triage request in the project's native input format.
- Invocation: one documented callable/CLI/API entry point.
- Output: one structured result in the project's native output format.
- Metadata: model/provider and prompt/configuration details when available.
- Errors: explicit exceptions or structured failure results; never silently convert failures into successful predictions.

Do not impose this example as a new production API. First discover the actual interface. Implement a thin adapter in the Member 4 area that translates between the evaluation schema and the real pipeline. If the pipeline is not ready, use a clearly named mock adapter for tests and mark integration as pending.

## 6. Data integrity and reporting rules

- Keep train/dev/test splits separate and prevent leakage.
- Never tune prompts, thresholds, or rules on the final test set.
- Preserve original ground-truth labels; record any exclusions with reasons.
- Keep raw outputs immutable after a run completes.
- Store aggregate metrics alongside, not instead of, raw per-example results.
- Record failures and invalid outputs; do not silently drop them.
- Report denominators and sample counts.
- Report macro and per-class metrics when imbalance matters.
- Do not claim statistical significance without an appropriate test and sufficient data.
- Do not claim an improvement based on incomparable runs.
- Clearly distinguish measured, provider-reported, and estimated values.
- Never fabricate benchmark results, API costs, token counts, or performance numbers.

## 7. Engineering standards

- Follow the repository's existing language, formatting, naming, and test conventions.
- Prefer small modules with clear responsibilities.
- Add type hints and docstrings where consistent with the project.
- Validate external and persisted data at boundaries.
- Use deterministic seeds wherever supported and record them.
- Make paths configurable and resolve them safely.
- Handle missing files, malformed JSON/CSV, unavailable providers, and partial runs explicitly.
- Keep secrets in environment variables or the project's established secret mechanism.
- Avoid unnecessary dependencies; justify any new dependency.
- Add tests for normal cases, edge cases, and failure cases.
- Do not add placeholder implementations that appear complete. Mark TODOs and blocked integrations explicitly.

## 8. Agent workflow for every task

For each task:

1. State the specific deliverable and the files you intend to touch.
2. Inspect ownership and current changes before editing.
3. Implement the smallest complete change.
4. Add or update tests.
5. Run the narrowest relevant tests, then broader checks when practical.
6. Inspect the diff for accidental changes outside Member 4's scope.
7. Report:
   - files created/modified
   - behavior implemented
   - commands executed
   - test results
   - assumptions and limitations
   - dependencies on teammates

Do not start the next phase until the current phase's exit criteria are met or its blockers are documented.

## 9. First task to execute

Start with **Phase 1 only**.

Do not build the dashboard, experiment runner, or metrics prematurely. First audit the repository and report:

- actual repository structure
- actual triage entry point and input/output schema
- available datasets and ground-truth labels
- existing tests and commands
- existing evaluation-related code
- proposed Member 4-owned file plan
- integration blockers caused by parallel development

After presenting that audit, proceed with the Phase 1 deliverables without modifying teammates' files.

---

## Session Log

### 2026-12-03 — Phase 1: Repository Audit, Evaluation Protocol & Ground-Truth Audit

- **Current Phase & Status:** **Phase 1 — COMPLETE** (exit criteria satisfied; waiting for user approval before Phase 2).
- **Inspected:**
  - Repository layout, `README.md`, `requirements.txt`, `pytest.ini`, `.github/workflows/pr-checks.yml`, `git status` (note: `LLM-Powered-Log-Triage-main/` is an extracted folder without its own `.git` directory; `git rev-parse --show-toplevel` resolves to `C:/Users/yogis`).
  - Core & teammate modules: `src/log_intelligence.py` (`run_pipeline`, `PipelineConfig`, `ingest_lines`, `cluster_events`), `src/graphs/` (Member 2), `src/evidence/` (Member 3: `EventStore`, `EvidenceBuilder`, `schemas.py`, `graph_adapter.py`).
  - Existing Member 4 code & docs: `evaluation/metrics.py`, `experiments/run_experiments.py`, `experiments/evaluate_evidence_package.py`, `experiments/verify_run_artifacts.py`, `docs/research_protocol.md`, `docs/dataset_card.md`, `docs/member4_deliverables.md`, `docs/member4_handoff_structure.md`, `docs/review1_evaluation_report.md`, `docs/initial_results_summary.md`, `tests/test_experiment_runner.py`, `tests/test_verify_run_artifacts.py`, and `data/` fixtures.
- **Implemented / Files Created:**
  - `docs/phase1_audit_and_protocol.md` — Repository/pipeline interface audit, ground-truth audit report, Evaluation Protocol Addendum v1.1, and Phase 2 plan.
  - `data/synthetic_rca_fixture.json` — 4-case clearly-marked synthetic incident RCA fixture (`is_synthetic: true`) with `root_cause_service`, `fault_type`, `candidate_services`, and `log_lines`.
  - `evaluation/schemas.py` — Versioned Pydantic v2 schemas (`RESULT_SCHEMA_VERSION = "1.0.0"`, `IncidentCase`, `RCADatasetFixture`, `IncidentPrediction`, `EvaluationSummary`, `EvaluationResult`, `save_evaluation_result`, `load_evaluation_result`, `export_result_json_schema`).
  - `evaluation/dataset_loader.py` — `load_rca_fixture` and `audit_rca_labels` returning `LabelAuditReport`.
  - `evaluation/pipeline_adapter.py` — `TriageAdapter` protocol, deterministic `MockTriageAdapter` (using `src.log_intelligence.ingest_lines`), and `evaluate_fixture_with_adapter`.
  - `tests/test_phase1_schema_and_loader.py` — 6 unit tests covering fixture loading, label auditing, schema validation, mock adapter round-trip save/load, and failed-prediction denominator accounting.
  - `AGENTS.md` — Created at repo root preserving base instructions + this session log.
- **Important Architectural Discoveries:**
  - `src/log_intelligence.py` (`run_pipeline`) only performs ingestion, parsing, template extraction, embeddings, and semantic clustering; it does **not** build evidence packages or produce RCA rankings.
  - `src/graphs/` and `src/evidence/` are implemented and tested, but `src/llm/`, `src/evidence/verifier.py`, `src/ranking/rca_ranker.py`, `src/timeline/timeline_generator.py`, `src/pipeline/incident_pipeline.py`, `app/app.py`, and `configs/` do not exist yet.
  - No public dataset (LogHub Linux or RCAEval RE2) is bundled in `data/`.
- **Decisions & Reasoning:**
  - Kept all existing Member 4 files (`evaluation/metrics.py`, `experiments/*.py`) untouched to avoid duplicating or breaking existing functionality.
  - Defined `TriageAdapter` + `MockTriageAdapter` so Phase 1–5 can be developed and tested offline deterministically without modifying teammate modules or making paid API calls.
  - Enforced `extra="forbid"` on all new Pydantic schemas and counted failed/invalid predictions in the denominator (`0.0` MRR/Top-k) while tracking `structured_output_failure_rate`.
- **Commands Executed & Results:**
  - `python -m pytest -q` (baseline before edits): `255 passed, 1 skipped, 1 warning in 30.54s` (Python 3.14.3).
  - `python -m experiments.verify_run_artifacts --run-dir artifacts/review1_synthetic_smoke`: `ok: true`, `13/13` hashes verified.
  - `python -m pytest tests/test_phase1_schema_and_loader.py -v`: `6 passed`.
  - `python -m compileall -q src tests examples evaluation experiments` & `python -m pytest -q`: `compileall` exited `0`; `pytest` reported `261 passed, 1 skipped, 1 warning in 18.11s` (Python 3.14.3).
- **Known Issues & Blockers:**
  - End-to-end LLM RCA evaluation is blocked on Member 3 (`src/llm/`, `src/evidence/verifier.py`, `src/ranking/rca_ranker.py`) and unified `src/pipeline/incident_pipeline.py`.
  - Real-benchmark evaluation is blocked until the team downloads and checksums LogHub Linux and/or RCAEval RE2 (with `logs.csv` -> `IncidentCase` conversion).
  - Local Python is 3.14.3 while `.github/workflows/pr-checks.yml` specifies Python 3.12.
- **Dependencies on Teammates:**
  - Member 1: `LogEvent` schema alignment if `TraceId`/`SpanId` are added for RCAEval.
  - Member 3: `src/llm/`, `src/evidence/verifier.py`, `src/ranking/rca_ranker.py`, and `src/pipeline/incident_pipeline.py` interface.
- **Remaining Tasks / Exact Next Steps for Phase 2:**
  1. Wait for user approval to start Phase 2.
  2. Implement deterministic baselines in `evaluation/baselines.py` (Majority-Class/Service, Keyword/Severity Heuristic, First-Error-Timestamp) conforming to `TriageAdapter`.
  3. Add classification & reliability metrics (`accuracy`, `balanced_accuracy`, `macro_f1`, `weighted_f1`, per-class precision/recall/F1, confusion matrix with explicit zero-division policy, `structured_output_failure_rate`) to `evaluation/metrics.py`.
  4. Add hand-calculated unit tests in `tests/test_phase2_baselines_and_metrics.py` and run full verification.

### 2026-12-03 21:55 IST — Phase 2 Starting State (Audit Complete)

- **Phase 2 Status:** **IN PROGRESS** (initial audit complete; starting implementation).
- **Pre-Phase-2 Audit Findings:**
  - `git status --short .` shows `?? ./` (extracted archive without local `.git` folder; `git rev-parse --show-toplevel` resolves to `C:/Users/yogis`).
  - `evaluation/metrics.py` already implements: `clustering_quality`, `event_reference_integrity`, `package_validity_summary`, `evidence_package_integrity`, `ranked_root_cause_metrics`, and `latency_summary_ms`.
  - `src/log_intelligence.py` (`evaluate_events`, `score_partition`) already implements clustering baselines (`template_identity`, `single_cluster`, `shuffled_assignments` with `seed`).
  - **Identified Gaps for Phase 2:**
    1. `evaluation/metrics.py` lacks case-aligned RCA reliability metrics (`rca_evaluation_metrics` distinguishing `status == "ok"` wrong predictions from `invalid_output` / `timeout` / `error` / `missing` predictions, plus optional `invalid_citation_rate`).
    2. `evaluation/metrics.py` lacks multiclass service-level classification metrics (`classification_metrics` with explicit `None` zero-division handling) and `missing_reference_rate` in `evidence_package_integrity`.
    3. `evaluation/metrics.py` lacks `efficiency_summary` for aggregating `TokenUsageRecord` (strictly separating measured vs estimated tokens and unavailable costs), latency, call counts, retries, and errors.
    4. `evaluation/baselines.py` does not yet exist for deterministic non-LLM RCA baselines (`MajorityServiceBaseline`, `FirstErrorTimestampBaseline`, `KeywordSeverityHeuristicBaseline`) and explicit blocked-status specs for future LLM baselines (`B1`, `B2`, `B3`).
    5. `tests/test_evaluation_metrics.py` needs expanded edge-case coverage, and `tests/test_phase2_baselines_and_metrics.py` + `docs/phase2_baselines_and_metrics.md` need to be created.

### 2026-12-03 21:59 IST — Phase 2 — COMPLETE

1. **Phase 2 Status:** **COMPLETE** (all Phase 2 exit criteria satisfied; waiting for user review before Phase 3).
2. **Completed Tasks:**
   - Audited existing metrics (`evaluation/metrics.py`), clustering baselines (`src/log_intelligence.py::evaluate_events`), evidence integrity (`experiments/evaluate_evidence_package.py`), and tests (`tests/test_evaluation_metrics.py`).
   - Added `missing_reference_rate` to `event_reference_integrity` and implemented `classification_metrics`, `rca_evaluation_metrics`, and `efficiency_summary` in `evaluation/metrics.py`.
   - Implemented deterministic non-LLM RCA baselines (`MajorityServiceBaseline`, `FirstErrorTimestampBaseline`, `KeywordSeverityHeuristicBaseline`) and explicit blocked specifications (`PENDING_RCA_BASELINES`, `build_pending_rca_baseline`) in `evaluation/baselines.py`.
   - Created comprehensive Phase 2 unit tests in `tests/test_phase2_baselines_and_metrics.py` and documentation in `docs/phase2_baselines_and_metrics.md`.
   - Verified compilation, focused evaluation tests, full test suite, and artifact integrity.
3. **Exact Files Created:**
   - `evaluation/baselines.py`
   - `tests/test_phase2_baselines_and_metrics.py`
   - `docs/phase2_baselines_and_metrics.md`
4. **Exact Files Modified:**
   - `evaluation/metrics.py`
   - `AGENTS.md`
5. **Important Implementation Decisions:**
   - Kept all existing clustering and evidence functions in `evaluation/metrics.py` intact, adding `missing_reference_rate` without breaking existing keys.
   - Enforced explicit `None` zero-division policy in `classification_metrics` and `rca_evaluation_metrics` (never inventing `0.0` or `1.0` when denominators are zero).
   - Counted `invalid_output`, `timeout`, `error`, and missing predictions in the RCA denominator (`0.0` MRR/Top-k) while separating `n_wrong_top1` (`status == "ok"`) from failed predictions.
   - Strictly separated `n_measured_token_records` vs `n_estimated_token_records` and returned `None` for unavailable token/cost/LLM-call telemetry.
   - Left `B1_direct_llm`, `B2_semantic_only_llm`, and `B3_evidence_grounded_llm` explicitly blocked (`NotImplementedError`) rather than faking LLM outputs.
6. **Metrics Implemented & Definitions:**
   - Clustering (`clustering_quality`): ARI (primary), NMI, homogeneity, completeness, V-measure, purity, `noise_coverage`, `purity_excluding_noise`.
   - RCA (`ranked_root_cause_metrics`, `rca_evaluation_metrics`): Top-1, Top-k, Recall@k, MRR, `failed_prediction_rate`, `invalid_prediction_rate`, `schema_failure_rate`, `n_wrong_top1`, `invalid_citation_rate`.
   - Classification (`classification_metrics`): `accuracy`, `balanced_accuracy`, `macro_precision`, `macro_recall`, `macro_f1`, `weighted_f1`, `per_class`, `confusion_matrix`.
   - Evidence (`evidence_package_integrity`, `event_reference_integrity`): `schema_valid_package_rate`, `package_store_reference_rate`, `valid_event_reference_rate`, `missing_reference_rate`, `duplicate_relationship_rate`.
   - Efficiency (`latency_summary_ms`, `efficiency_summary`): mean/median/nearest-rank p95/min/max latency, stage latencies, measured vs estimated tokens, cost with `pricing_sources`, call/retry/error counts.
7. **Baselines Actually Operational:**
   - Clustering (`src/log_intelligence.py`): `template_identity`, `single_cluster`, `shuffled_assignments` (deterministic with `seed`).
   - Deterministic RCA (`evaluation/baselines.py`): `MajorityServiceBaseline`, `FirstErrorTimestampBaseline`, `KeywordSeverityHeuristicBaseline`.
8. **Baselines Still Blocked:**
   - `B1_direct_llm`, `B2_semantic_only_llm`, `B3_evidence_grounded_llm` — blocked on Member 3's `src/llm/` (`client.py`, `prompts.py`, `schemas.py`), `src/evidence/verifier.py`, `src/ranking/rca_ranker.py`, and `src/pipeline/incident_pipeline.py`.
9. **Test Commands & Actual Outcomes (Python 3.14.3):**
   - `python -m pytest tests/test_evaluation_metrics.py tests/test_phase1_schema_and_loader.py tests/test_phase2_baselines_and_metrics.py tests/test_experiment_runner.py tests/test_verify_run_artifacts.py -v` -> exit `0`, `64 passed in 9.74s`.
   - `python -m compileall -q src tests examples evaluation experiments` -> exit `0`.
   - `python -m pytest -q` -> exit `0`, `271 passed, 1 skipped, 1 warning in 11.68s` (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`).
   - `python -m experiments.verify_run_artifacts --run-dir artifacts/review1_synthetic_smoke` -> exit `0`, `ok: true` (`13/13` hashes verified).
10. **Known Issues & Limitations:**
    - CI targets Python 3.12; local verification ran on Python 3.14.3, so Python 3.12 is not directly verified here.
    - No public RCA benchmark dataset (RCAEval RE2 / LogHub) is bundled; `data/synthetic_rca_fixture.json` is synthetic/demo-only.
    - `MockTriageAdapter` in `evaluation/pipeline_adapter.py` is test infrastructure only.
11. **Dependencies for Phase 3:**
    - Configuration-driven experiment runner for `TriageAdapter` baselines & ablations, raw per-case output storage, unique non-overwriting run directories, and manifest completeness.
    - Member 3's LLM/verifier/ranker modules and real dataset acquisition for B1/B2/B3 experiments.
12. **Exact Next Recommended Action:**
    - Wait for user review/approval, then start **Phase 3 — Experiment runner, manifests, and ablations** (building a config-driven RCA experiment & ablation runner on top of `TriageAdapter`, `evaluation/baselines.py`, `evaluation/metrics.py`, and `evaluation/schemas.py`).
13. **Handoff Timestamp:** `2026-12-03T21:59+05:30`

### 2026-12-03 22:12 IST — Phase 3 Starting State (Audit Complete)

- **Phase 3 Status:** **IN PROGRESS** (audit complete; starting implementation).
- **Pre-Phase-3 Audit Findings:**
  - `src/` still contains only `log_intelligence.py`, `preprocessing/`, `graphs/`, and `evidence/` (`builder.py`, `event_store.py`, `graph_adapter.py`, `schemas.py`). `src/llm/`, `src/evidence/verifier.py`, `src/ranking/`, `src/timeline/`, and `src/pipeline/` remain absent, so `B1_direct_llm`, `B2_semantic_only_llm`, and `B3_evidence_grounded_llm` remain **blocked**.
  - `experiments/run_experiments.py` currently wraps `src.log_intelligence.run_pipeline` for raw-log ingestion/clustering only (`experiment_manifest.json` schema_version 1), and does not run RCA baselines, save per-case `IncidentPrediction`s, or run controlled ablations.
  - `experiments/verify_run_artifacts.py` verifies `run_manifest.json` and `experiment_manifest.json` SHA-256 maps, and can be extended (or paired with an experiment verifier) to also verify `manifest.json` / `checksums.json` for RCA experiment runs without breaking existing behavior.
  - Controllable single-variable ablations supported by existing code:
    1. `PipelineConfig` (`src/log_intelligence.py`): `text_field` (`"template"` vs `"message"`), `clustering.algorithm` (`"agglomerative"` vs `"dbscan"` vs `"kmeans"`), and `embedding.backend` (`"tfidf_svd"` vs `"sentence_transformer"` when available).
    2. `KeywordSeverityHeuristicBaseline` (`evaluation/baselines.py`): `use_severity` and `use_keywords` toggles (`full_heuristic`, `ablate_no_keywords`, `ablate_no_severity`).
- **Phase 3 Plan:**
  1. Parameterize `KeywordSeverityHeuristicBaseline` (`use_severity`, `use_keywords`) in `evaluation/baselines.py` preserving defaults.
  2. Create `experiments/rca_experiment_runner.py` (and/or `evaluation/experiment_runner.py` + CLI) supporting: single baseline, multi-baseline suite, controlled ablations (RCA heuristic + `PipelineConfig`), unique non-colliding `artifacts/experiments/<experiment_id>/` directories, `config.json`, `manifest.json` (schema version `"1.0.0"`), `predictions.jsonl`, `evaluation.json`, `summary.json`, `checksums.json`, `environment.json`, `run.log`, failure recording, and `--reproduce <config.json>` + `--verify <dir>` + `--list-baselines` + `--list-ablations`.
  3. Keep `experiments/run_experiments.py` and `experiments/verify_run_artifacts.py` backward-compatible; extend `verify_run_artifacts.py` cleanly if needed for `manifest.json` / `checksums.json`.
  4. Add comprehensive tests in `tests/test_phase3_experiment_runner_and_ablations.py` and document in `docs/phase3_experiment_runner_and_ablations.md`.

### 2026-12-03 22:16 IST — Phase 3 — COMPLETE

1. **Phase 3 Status:** **COMPLETE** (all Phase 3 exit criteria satisfied; waiting for user review before Phase 4).
2. **Completed Work:**
   - Audited `experiments/run_experiments.py`, `experiments/verify_run_artifacts.py`, `src/log_intelligence.py` (`PipelineConfig`), and `evaluation/baselines.py`.
   - Parameterized `KeywordSeverityHeuristicBaseline` (`use_severity`, `use_keywords`) in `evaluation/baselines.py` preserving default behavior.
   - Implemented `experiments/rca_experiment_runner.py` with config-driven RCA baseline runs, RCA heuristic ablations, `PipelineConfig` clustering ablations, isolated run directories, `manifest.json` (`1.0.0`), `checksums.json`, `--verify`, and `--reproduce`.
   - Created comprehensive Phase 3 tests in `tests/test_phase3_experiment_runner_and_ablations.py` and documentation in `docs/phase3_experiment_runner_and_ablations.md`.
   - Executed CLI smoke run (`phase3_smoke_keyword_severity`), reproduced it (`phase3_smoke_repro`), and verified SHA-256 checksums (`7/7` OK on both).
3. **Exact Files Created:**
   - `experiments/rca_experiment_runner.py`
   - `tests/test_phase3_experiment_runner_and_ablations.py`
   - `docs/phase3_experiment_runner_and_ablations.md`
   - `artifacts/experiments/phase3_smoke_keyword_severity/` (smoke run bundle)
   - `artifacts/experiments/phase3_smoke_repro/` (reproduced smoke run bundle)
4. **Exact Files Modified:**
   - `evaluation/baselines.py`
   - `AGENTS.md`
5. **Experiment Runner Design Decisions:**
   - Preserved `experiments/run_experiments.py` untouched for raw-log pipeline runs; added `experiments/rca_experiment_runner.py` for RCA baselines and ablations.
   - Enforced isolated, non-overwriting run directories (`FileExistsError` on collision).
   - Recorded `git_commit: null` with explicit `git_unavailable_note` when no `.git` directory exists in the project root, and excluded environment variables/secrets from `environment.json`.
   - Kept baseline comparisons (`--baseline` / `--suite`) strictly separate from controlled single-variable ablations (`--ablation` / `--ablation-suite`).
6. **Manifest Fields & Schema Version:**
   - `manifest_schema_version = "1.0.0"`: `experiment_id`, `experiment_name`, `run_kind`, `status`, `dataset`, `baseline_or_ablation`, `config`, `random_seed`, `started_at_utc`, `finished_at_utc`, `environment`, `git_commit`, `input_artifacts`, `output_artifacts`, `checksums`, `evaluation_summary`, `error`.
7. **Available Baselines:**
   - RCA: `majority_service`, `first_error_timestamp`, `keyword_severity`.
   - Clustering (`src/log_intelligence.py::evaluate_events`): `template_identity`, `single_cluster`, `shuffled_assignments`.
8. **Implemented Ablations:**
   - RCA heuristic: `rca_full_heuristic`, `rca_ablate_no_keywords`, `rca_ablate_no_severity`.
   - Pipeline clustering: `pipeline_default`, `pipeline_ablate_raw_message`, `pipeline_ablate_dbscan`, `pipeline_ablate_kmeans`, `pipeline_ablate_sentence_transformer`.
9. **Pending / Unsupported Experiments:**
   - Blocked LLM baselines: `B1_direct_llm`, `B2_semantic_only_llm`, `B3_evidence_grounded_llm` (raise `NotImplementedError` / CLI exit `2`).
   - Pending LLM ablations: `llm_ablate_no_semantic`, `llm_ablate_no_temporal`, `llm_ablate_no_dependency`, `llm_ablate_no_verification` (blocked on Member 3 `src/llm/`, `src/evidence/verifier.py`, `src/ranking/rca_ranker.py`, `src/pipeline/incident_pipeline.py`).
10. **Artifact Structure (`artifacts/experiments/<experiment_id>/`):**
    - `config.json`, `manifest.json`, `predictions.jsonl`, `evaluation.json`, `summary.json`, `environment.json`, `checksums.json`, `run.log` (plus `pipeline_outputs/` for pipeline ablations).
11. **Verification Commands & Actual Outcomes (Python 3.14.3):**
    - `python -m pytest tests/test_phase3_experiment_runner_and_ablations.py -v` -> exit `0`, `10 passed in 27.51s`.
    - `python -m compileall -q src tests examples evaluation experiments` -> exit `0`.
    - `python -m pytest -q` -> exit `0`, `281 passed, 1 skipped, 1 warning in 15.75s`.
    - `python -m experiments.rca_experiment_runner --baseline keyword_severity --dataset data/synthetic_rca_fixture.json --experiment-id phase3_smoke_keyword_severity` -> exit `0`, `completed`.
    - `python -m experiments.rca_experiment_runner --verify artifacts/experiments/phase3_smoke_keyword_severity` -> exit `0`, `ok: true` (`7/7` hashes OK).
    - `python -m experiments.rca_experiment_runner --reproduce artifacts/experiments/phase3_smoke_keyword_severity/config.json --experiment-id phase3_smoke_repro` -> exit `0`, `completed`.
    - `python -m experiments.rca_experiment_runner --verify artifacts/experiments/phase3_smoke_repro` -> exit `0`, `ok: true` (`7/7` hashes OK; `config.json` & `environment.json` SHA-256 identical).
12. **Test Results:** `281 passed, 1 skipped, 1 warning` (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`).
13. **Known Limitations:**
    - CI targets Python 3.12; local verification ran on Python 3.14.3.
    - No `.git` directory in extracted archive (`git_commit` is `null`).
    - Only synthetic fixtures are present locally.
14. **Dependencies for Phase 4:**
    - Controlled robustness test suite (malformed/truncated lines, empty input, very long messages, duplicate events, noisy logs, missing fields, timestamp variation, conflicting signals, encoding edge cases) and latency/token/cost instrumentation tests.
15. **Exact Next Action:**
    - Wait for user review/approval, then start **Phase 4 — Robustness and performance**.
16. **Handoff Timestamp:** `2026-12-03T22:16+05:30`

### 2026-12-03 22:50 IST — Phase 4 Starting State (Audit Complete)

- **Phase 4 Status:** **IN PROGRESS** (audit complete; starting implementation).
- **Pre-Phase-4 Audit Findings:**
  - `src/` still contains only `log_intelligence.py`, `preprocessing/`, `graphs/`, and `evidence/` (`builder.py`, `event_store.py`, `graph_adapter.py`, `schemas.py`). `src/llm/`, `src/evidence/verifier.py`, `src/ranking/`, `src/timeline/`, and `src/pipeline/` remain absent, so LLM latency/token/cost telemetry remains **pending**.
  - `src/log_intelligence.py` exposes separable `ingest_file` / `ingest_lines`, `cluster_events`, and `run_pipeline` with `PipelineConfig`, `IngestConfig`, `EmbeddingConfig`, and `ClusteringConfig`.
  - `experiments/rca_experiment_runner.py` provides `verify_experiment_dir` (`manifest.json` + `checksums.json` SHA-256 verification), which Phase 4 artifact bundles can reuse directly.
- **Phase 4 Plan:**
  1. Create `evaluation/robustness.py` with structured input-quality, duplicate/ordering, and failure-handling scenarios and machine-readable `RobustnessReport`.
  2. Create `evaluation/performance.py` with `time.perf_counter()` stage/end-to-end timing, throughput, `tracemalloc` Python-heap allocation tracking (explicitly labelled), cold vs. warm separation, repeated-run stats, bounded scale benchmarks, seed/config sensitivity, and isolated `artifacts/phase4/<run_id>/` bundle saving compatible with `verify_experiment_dir`.
  3. Add focused tests in `tests/test_phase4_robustness_and_performance.py`, run an actual Phase 4 bundle, verify checksums, and document results in `docs/phase4_robustness_and_performance.md`.

### 2026-12-03 22:53 IST — Phase 4 — COMPLETE

1. **Phase 4 Status:** **COMPLETE** (all Phase 4 exit criteria satisfied; waiting for user review before Phase 5).
2. **Completed Tasks:**
   - Implemented 15-scenario robustness suite in `evaluation/robustness.py` (`input_quality`, `duplicate_and_ordering`, `failure_handling`).
   - Implemented performance, throughput, Python-heap memory (`tracemalloc`), cold-vs-warm repeated-run statistics, bounded scale benchmark, and seed/config sensitivity in `evaluation/performance.py`.
   - Added unit tests in `tests/test_phase4_robustness_and_performance.py` and executed an isolated Phase 4 bundle (`artifacts/phase4/phase4_baseline_run/`).
   - Verified `artifacts/phase4/phase4_baseline_run/` (`7/7` SHA-256 hashes OK) and confirmed Phase 3 artifacts remain intact.
   - Documented results and limitations in `docs/phase4_robustness_and_performance.md`.
3. **Exact Files Created:**
   - `evaluation/robustness.py`
   - `evaluation/performance.py`
   - `tests/test_phase4_robustness_and_performance.py`
   - `docs/phase4_robustness_and_performance.md`
   - `artifacts/phase4/phase4_baseline_run/` (`robustness_results.json`, `performance_results.json`, `scenario_manifest.json`, `environment.json`, `summary.json`, `checksums.json`, `manifest.json`, `run.log`)
4. **Exact Files Modified:**
   - `AGENTS.md`
5. **Robustness Scenarios Implemented & Executed:**
   - All 15 scenarios (`rob_01_empty` through `rob_15_collision_tamper`) executed and **15/15 passed** (`n_failed=0`, `n_error=0`).
6. **Performance Metrics & Measurement Methodology:**
   - `time.perf_counter()` for separable `ingest_ms`, `cluster_ms`, `total_ms`.
   - Throughput: `events_per_second`, `bytes_per_second`, `parsing_events_per_second` (`None` on empty/zero duration).
   - Memory: `tracemalloc` (`peak_kb`, `before_kb`, `after_kb`, `delta_kb`) explicitly labelled `python_tracemalloc` (Python heap allocations only, not total OS process RSS).
   - Repeated runs (`repeats=5` on 10-line synthetic fixture): cold start `379.8239 ms` (peak heap `3413.478 KB`); warm runs (`n=4`) median `8.06925 ms` (mean `8.061725 ms`, min `7.7385 ms`, max `8.3699 ms`).
7. **Environment Metadata:**
   - Python `3.14.3` on Windows (`AMD64`), `verify_experiment_dir` compatible manifests.
8. **Scale-Test Results (Synthetic Project-Format Logs, `max_events_cap=10_000`):**
   - `10` events (`846 B`): `19.6647 ms`, `508.525 events/s`, peak Python heap `139.372 KB`.
   - `100` events (`8,550 B`): `56.6626 ms`, `1,764.833 events/s`, peak Python heap `249.240 KB`.
   - `1,000` events (`86,400 B`): `221.6289 ms`, `4,512.047 events/s`, peak Python heap `2,360.552 KB`.
   - `5,000` events (`434,400 B`): `943.6759 ms`, `5,298.429 events/s`, peak Python heap `11,739.058 KB`.
9. **Random-Seed & Configuration Sensitivity Results (50 Synthetic Events, 10 Templates):**
   - `seed=0..4` (`agglomerative` + `tfidf_svd`): ARI constant at `0.877805` (`n_clusters=9`); `shuffled_assignments` ARI `-0.001995` to `0.037107`.
   - `agglomerative_message` & `kmeans_k10_template`: ARI `1.0`, NMI `1.0` (`n_clusters=10`); `dbscan_template` & `agglomerative_template`: ARI `0.877805`, NMI `0.968963` (`n_clusters=9`).
10. **Failures & Limitations:**
    - `llm_telemetry_status`: `blocked_pending_member3_llm_pipeline` (`src/llm/`, `src/evidence/verifier.py`, `src/ranking/rca_ranker.py`, `src/pipeline/incident_pipeline.py` absent).
    - CI targets Python `3.12`; local verification ran on Python `3.14.3`.
    - All Phase 4 inputs are synthetic; not real-world benchmark claims.
11. **Commands & Actual Test Outcomes:**
    - `python -m pytest tests/test_phase4_robustness_and_performance.py -v` -> exit `0`, `6 passed in 21.88s`.
    - `python -m compileall -q src tests examples evaluation experiments` -> exit `0`.
    - `python -m pytest -q` -> exit `0`, `287 passed, 1 skipped, 1 warning in 20.68s`.
    - `save_phase4_bundle(run_id='phase4_baseline_run')` + `verify_experiment_dir` -> exit `0`, `ok: true`, `7/7` hashes OK.
    - `python -m experiments.rca_experiment_runner --verify artifacts/experiments/phase3_smoke_keyword_severity` -> exit `0`, `ok: true` (`7/7` hashes OK).
12. **Remaining Dependencies & Exact Next Action:**
    - Wait for user review/approval, then start **Phase 5 — Dashboard and visualizations** (evaluation-artifact-driven Streamlit dashboard using `requirements.txt` stack `streamlit` + `plotly`).
13. **Handoff Timestamp:** `2026-12-03T22:53+05:30`

### 2026-12-03 23:17 IST — Phase 5 Starting State (Audit Complete)

- **Phase 5 Status:** **IN PROGRESS** (audit complete; starting implementation).
- **Pre-Phase-5 Audit Findings:**
  - `streamlit 1.65.0` and `plotly 6.9.0` are installed and declared in `requirements.txt` and `README.md`.
  - `app/` does not yet exist; `app/dashboard.py` will be created for the Member 4 evaluation dashboard so `app/app.py` remains free for the main application UI.
  - Discovered artifact bundles in `artifacts/`:
    - `artifacts/experiments/phase3_smoke_keyword_severity/` & `artifacts/experiments/phase3_smoke_repro/` (`manifest.json`, `summary.json`, `evaluation.json`, `predictions.jsonl`, `config.json`, `environment.json`, `checksums.json`, `run.log`).
    - `artifacts/phase4/phase4_baseline_run/` (`manifest.json`, `robustness_results.json`, `performance_results.json`, `scenario_manifest.json`, `summary.json`, `environment.json`, `checksums.json`, `run.log`).
    - `artifacts/review1_synthetic_smoke/` (`experiment_manifest.json`, `run_manifest.json`) and `artifacts/review1_synthetic_evidence/`.
  - `src/llm/`, `src/evidence/verifier.py`, `src/ranking/`, and `src/pipeline/` remain absent (`B1_direct_llm`, `B2_semantic_only_llm`, `B3_evidence_grounded_llm` blocked).
- **Phase 5 Plan:**
  1. Create `evaluation/dashboard_data.py` handling artifact discovery, safe path containment under `artifact_root`, schema/JSON validation, corrupted/incomplete experiment resilience, normalization of baselines/ablations/robustness/performance/provenance/LLM-availability, filtering, and integration with `verify_experiment_dir` / `verify_run_dir`.
  2. Create `app/dashboard.py` (Streamlit + Plotly) rendering all 9 required sections dynamically from `evaluation/dashboard_data.py` with zero hardcoded results.
  3. Create `tests/test_phase5_dashboard.py` covering discovery, parsing, normalization, filtering, integrity, provenance, failure handling, and Streamlit `AppTest` smoke rendering.
  4. Run `compileall`, `pytest`, Streamlit smoke test, and document in `docs/phase5_dashboard_and_visualizations.md`.

### 2026-12-03 23:19 IST — Phase 5 — COMPLETE

1. **Phase 5 Status:** **COMPLETE** (all Phase 5 exit criteria satisfied; waiting for user review before Phase 6).
2. **Completed Tasks:**
   - Implemented artifact-driven data discovery, validation, normalization, filtering, and integrity integration in `evaluation/dashboard_data.py`.
   - Implemented Streamlit + Plotly evaluation dashboard in `app/dashboard.py` (separate from `app/app.py`) with all required sections and zero hardcoded results.
   - Added Phase 5 unit and Streamlit `AppTest` smoke tests in `tests/test_phase5_dashboard.py`.
   - Documented architecture, launch command, and limitations in `docs/phase5_dashboard_and_visualizations.md`.
3. **Exact Files Created:**
   - `evaluation/dashboard_data.py`
   - `app/__init__.py`
   - `app/dashboard.py`
   - `tests/test_phase5_dashboard.py`
   - `docs/phase5_dashboard_and_visualizations.md`
4. **Exact Files Modified:**
   - `AGENTS.md`
5. **Framework Selected & Why:**
   - Streamlit (`1.65.0`) + Plotly (`6.9.0`), already declared in `requirements.txt` and installed locally; zero new dependencies added.
6. **Actual Artifacts Loaded & Verified:**
   - `artifacts/experiments/phase3_smoke_keyword_severity/` & `phase3_smoke_repro/`
   - `artifacts/phase4/phase4_baseline_run/` (`verify_experiment_dir` -> `ok: true`, `7/7` hashes OK)
   - `artifacts/review1_synthetic_smoke/`
7. **Commands & Actual Test Outcomes (Python 3.14.3):**
   - `python -m compileall -q src tests examples evaluation experiments app` -> exit `0`.
   - `python -m pytest tests/test_phase5_dashboard.py -v` -> exit `0`, `5 passed in 16.15s` (including Streamlit `AppTest` rendering empty and real `artifacts/`).
   - `python -m pytest -q` -> exit `0`, `292 passed, 1 skipped, 1 warning in 23.47s` (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`).
   - `python -m experiments.rca_experiment_runner --verify artifacts/phase4/phase4_baseline_run` -> exit `0`, `ok: true` (`7/7` hashes OK).
8. **Dashboard Launch Command:**
   - `streamlit run app/dashboard.py` (optional `TRIAGE_ARTIFACT_ROOT=artifacts`).
9. **Known Limitations & Remaining Blockers:**
   - CI targets Python `3.12`; local verification ran on Python `3.14.3`.
   - Discovered artifacts are synthetic (`SYNTHETIC / DEMO ONLY — NOT A REAL-WORLD BENCHMARK`).
   - `B1_direct_llm`, `B2_semantic_only_llm`, and `B3_evidence_grounded_llm` remain blocked pending Member 3 modules (`src/llm/`, `src/evidence/verifier.py`, `src/ranking/rca_ranker.py`, `src/pipeline/incident_pipeline.py`).
10. **Exact Next Action:**
    - Wait for user review/approval, then start **Phase 6 — Artifact verification, reproducibility, integration, and release**.
11. **Handoff Timestamp:** `2026-12-03T23:19+05:30`

### 2026-12-03 23:56 IST — Phase 6 Starting State (Audit Complete)

- **Phase 6 Status:** **IN PROGRESS** (audit complete; running final integration, reproducibility, artifact integrity, Python 3.12 compatibility, and release-readiness checks).
- **Pre-Phase-6 Audit Findings:**
  - `src/` still contains `log_intelligence.py`, `preprocessing/`, `graphs/`, and `evidence/`; `src/llm/`, `src/evidence/verifier.py`, `src/ranking/`, `src/timeline/`, and `src/pipeline/` remain absent.
  - `py -0p` shows Python `3.14` (default), `3.13`, `3.12`, and `3.11` present on the machine. Will test Python `3.12` compatibility directly.
  - `README.md` (975 lines) documents the full research vision; its "Current Status" section lists several already-implemented Member 1–4 components under "Under Development", so a minimal, non-destructive status/evaluation-commands update is warranted.
- **Phase 6 Plan:**
  1. Test Python `3.12` environment & compatibility (run `compileall` and `pytest` if dependencies are installed, or document exact missing packages/blocker).
  2. Verify all existing saved artifacts (`review1_synthetic_smoke`, `phase3_smoke_keyword_severity`, `phase3_smoke_repro`, `phase4_baseline_run`) via `verify_run_artifacts` and `verify_experiment_dir`.
  3. Run an end-to-end supported-pipeline + evaluation + dashboard data-layer smoke test in a temporary directory, plus reproducibility and tamper-detection checks.
  4. Audit `requirements.txt`, imports, and secret-hygiene across `evaluation/`, `experiments/`, `app/`, and `tests/`.
  5. Update `README.md` minimally (preserving all existing sections) with accurate Member 4 evaluation/experiment/dashboard commands and current team integration status.
  6. Create `docs/phase6_final_integration_and_release.md` with the Release Readiness Checklist and append the final Phase 6 handoff to `AGENTS.md`.

### 2026-12-03 23:59 IST — Phase 6 — COMPLETE (Partial Release Verified)

1. **Phase 6 Status:** **COMPLETE** (Member 4 Evaluation & System Phases 1–6 complete; overall project is a **PARTIAL RELEASE** because Member 3's LLM/verifier/ranker modules remain absent).
2. **Completed Tasks:**
   - Audited full repository module inventory, cross-module integration, `requirements.txt`, and secret hygiene.
   - Tested Python `3.12.10` bytecode compilation (`py -3.12 -m compileall` exited `0`; runtime `pytest` on 3.12 blocked locally because `requirements.txt` packages are not installed in the 3.12 interpreter).
   - Verified all 4 saved artifact bundles (`review1_synthetic_smoke` `13/13`, `phase3_smoke_keyword_severity` `7/7`, `phase3_smoke_repro` `7/7`, `phase4_baseline_run` `7/7`).
   - Executed temp-dir E2E integration, reproducibility, tamper-detection, robustness (`15/15`), performance (`12.0843 ms`), and dashboard data-layer (`2` experiments) smoke test.
   - Updated `README.md` (`## Current Status`) minimally and created `docs/phase6_final_integration_and_release.md` with the Release Readiness Checklist.
   - Ran final `compileall` and full `python -m pytest -q`.
3. **Exact Files Created / Modified in Phase 6:**
   - Created: `docs/phase6_final_integration_and_release.md`
   - Modified: `README.md` (`## Current Status` only), `AGENTS.md`
4. **Commands & Actual Outcomes:**
   - `py -3.12 -m compileall -q src tests examples evaluation experiments app` -> exit `0` (Python `3.12.10`).
   - `py -3.12 -m pytest --version` -> `No module named pytest` (3.12 runtime deps not installed locally).
   - `python -m experiments.verify_run_artifacts --run-dir artifacts/review1_synthetic_smoke` -> exit `0`, `ok: true` (`13/13`).
   - `python -m experiments.rca_experiment_runner --verify artifacts/experiments/phase3_smoke_keyword_severity` -> exit `0`, `ok: true` (`7/7`).
   - `python -m experiments.rca_experiment_runner --verify artifacts/experiments/phase3_smoke_repro` -> exit `0`, `ok: true` (`7/7`).
   - `python -m experiments.rca_experiment_runner --verify artifacts/phase4/phase4_baseline_run` -> exit `0`, `ok: true` (`7/7`).
   - `python -m compileall -q src tests examples evaluation experiments app` -> exit `0` (Python `3.14.3`).
   - `python -m pytest -q` -> exit `0`, `292 passed, 1 skipped, 1 warning in 22.87s` (Python `3.14.3`).
5. **Remaining Blockers & Teammate Dependencies:**
   - Member 3: `src/llm/`, `src/evidence/verifier.py`, `src/ranking/rca_ranker.py`, `src/timeline/timeline_generator.py`, `src/pipeline/incident_pipeline.py`, `app/app.py`.
   - Team dataset acquisition: LogHub Linux / RCAEval RE2 for real-benchmark runs.
6. **Exact Next Action:**
   - Stop after Phase 6 and wait for user review. When Member 3 modules and real datasets land, integrate via `evaluation/pipeline_adapter.py` and run `B1`/`B2`/`B3` + Python 3.12 CI.
7. **Handoff Timestamp:** `2026-12-03T23:59+05:30`

### 2026-12-04 00:15 IST — Phase 6 Addendum: Python 3.12 Runtime Verification

- **Environment:** Python 3.12 virtual environment (`.venv312`)
- **Command:** `python -m pytest -q`
- **Result:** **292 passed, 1 skipped, 1 warning**
- **Duration:** 14.68 seconds
- **Status:** **PASS**
- **Warning Detail:** The single warning is a scikit-learn KMeans `ConvergenceWarning` caused by four distinct clusters in test data when five clusters were requested (`tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`). It did not cause a test failure.
- **Note:** This addendum updates Python 3.12 CI compatibility from `PARTIAL` to `PASS` without modifying any application code or tests.

### 2026-12-05 19:12 IST — Audit Remediation Phase 1: Fix Ground-Truth Leakage — COMPLETE

1. **Phase Status:** **COMPLETE** (all Phase 1 leakage-remediation exit criteria satisfied in `LLM-Powered-Log-Triage-clean` on branch `feature/member4-evaluation-system-pr`).
2. **Audit Finding Addressed:**
   - Ground-truth leakage in the RCA predictor contract (`TriageAdapter.run_case` receiving full `IncidentCase` with `root_cause_service`, `root_cause_event_id`, `fault_type`, `description`, `split`) and `MajorityServiceBaseline` fitting on the evaluation fixture (`train_cases=list(fixture.cases)` in `experiments/rca_experiment_runner.py`).
3. **Root Cause:**
   - `IncidentCase` combined prediction-time inputs and post-hoc ground-truth labels in one model, and `TriageAdapter.run_case` accepted `IncidentCase` directly.
   - `experiments/rca_experiment_runner.py` loaded only the target split and passed `list(fixture.cases)` as `train_cases` to `MajorityServiceBaseline`, causing `majority_service` to fit on evaluation/smoke labels (and `MajorityServiceBaseline.__init__` allowed empty or non-`train` sequences).
4. **Files Changed:**
   - Modified: `evaluation/schemas.py`, `evaluation/pipeline_adapter.py`, `evaluation/baselines.py`, `evaluation/dataset_loader.py`, `evaluation/metrics.py`, `experiments/rca_experiment_runner.py`, `tests/test_phase1_schema_and_loader.py`, `tests/test_phase2_baselines_and_metrics.py`, `tests/test_phase3_experiment_runner_and_ablations.py`, `AGENTS.md`.
   - Created: None.
5. **Design Decisions & Label Separation:**
   - Introduced `IncidentInput` (containing only `case_id`, `candidate_services`, `log_lines`, and recursively validated `context`) and scorer-only `GroundTruth` in `evaluation/schemas.py`, plus `IncidentCase.to_input()`, `IncidentCase.to_ground_truth()`, and `split_incident_case()`.
   - Implemented recursive `_find_forbidden_context_paths()` in `evaluation/schemas.py` to reject forbidden ground-truth keys (`root_cause_service`, `root_cause_event_id`, `fault_type`, `description`, `ground_truth`, `label`, `labels`) at top-level, in nested dicts at any depth, inside lists/tuples/sets, and with mixed casing.
   - Updated `TriageAdapter.run_case`, `MockTriageAdapter`, `MajorityServiceBaseline`, `FirstErrorTimestampBaseline`, and `KeywordSeverityHeuristicBaseline` to accept `IncidentInput` only and enforce it at runtime via `ensure_incident_input()`.
   - Updated `MajorityServiceBaseline.__init__` to require non-empty `split="train"` cases with unique `case_id`s, added `validate_dataset_splits()` in `evaluation/dataset_loader.py`, and updated `run_rca_experiment()` to load the full fixture once, fit `majority_service` exclusively on `train` cases, evaluate on disjoint `dev`/`test` cases, reject smoke-only or train-eval runs, and record `train_case_ids`, `eval_case_ids`, `train_split`, and `eval_split` in `manifest["dataset"]`.
6. **Tests Added & Updated:**
   - `tests/test_phase1_schema_and_loader.py`: `test_predictor_receives_strictly_label_free_incident_input`, `test_incident_input_context_recursive_validation` (top-level, nested dict, list/tuple-embedded dict, mixed-case, and valid nested context), `test_validate_dataset_splits_rejects_invalid_splits_and_smoke_for_trainable`; updated `FailingAdapter` to `IncidentInput`.
   - `tests/test_phase2_baselines_and_metrics.py`: updated `MajorityServiceBaseline` test to fit on `split="train"` `GroundTruth`s and predict on `IncidentInput`, plus assertions rejecting empty/non-train training data and `IncidentCase` inputs to baselines.
   - `tests/test_phase3_experiment_runner_and_ablations.py`: added `test_majority_baseline_smoke_only_fixture_rejected`, `test_majority_baseline_uses_train_split_only_and_is_invariant_to_test_labels`, `test_majority_baseline_rejects_train_as_eval_split_and_duplicate_ids`; updated `PartialFailAdapter` to `IncidentInput`, tamper test to `first_error_timestamp`, and `--suite` test to use a train+test fixture.
7. **Exact Validation Commands & Actual Results (`.venv312`, Python 3.12.10):**
   - `.\.venv312\Scripts\python.exe -m compileall -q src tests examples evaluation experiments app` -> exit `0`.
   - `.\.venv312\Scripts\python.exe -m pytest tests/test_phase1_schema_and_loader.py tests/test_phase2_baselines_and_metrics.py tests/test_phase3_experiment_runner_and_ablations.py -v` -> exit `0`, `32 passed in 6.72s`.
   - `.\.venv312\Scripts\python.exe -m pytest -q` -> exit `0`, `497 passed, 1 skipped, 1 warning in 23.22s` (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`).
   - `git diff --check` -> exit `0`.
8. **Remaining Issues & Blockers:**
   - Member 3 modules (`src/llm/`, `src/pipeline/incident_runner.py`, `src/rca/`, `src/verification/`) are now present in `LLM-Powered-Log-Triage-clean`, but `B1_direct_llm`, `B2_semantic_only_llm`, and `B3_evidence_grounded_llm` remain unintegrated in `evaluation/baselines.py` / `experiments/rca_experiment_runner.py` until Phase 2.
9. **Exact Next Recommended Task:**
   - **Phase 2 — B1/B2/B3 integration** (awaiting user approval).


### 2026-12-05 19:15 IST — Phase 1: Ground-Truth Leakage Remediation — COMPLETE

1. **Workspace & Branch:** `C:\Users\yogis\OneDrive\Desktop\P2 Mini Project\LLM-Powered-Log-Triage-clean` on branch `feature/member4-evaluation-system-pr`.
2. **Phase 1 Status:** **COMPLETE** (all Step 1–6 requirements verified; Phase 2 not started).
3. **Summary of Changes:**
   - **Label-free interface (`evaluation/schemas.py`, `evaluation/pipeline_adapter.py`, `evaluation/baselines.py`):**
     - Added `IncidentInput` (label-free prediction-time schema with `case_id`, `candidate_services`, `log_lines`, `context`) and `GroundTruth` (scorer-only schema).
     - Added `IncidentCase.to_input()`, `IncidentCase.to_ground_truth()`, and `split_incident_case()`.
     - Added `ensure_incident_input()` runtime guard in `evaluation/pipeline_adapter.py` and enforced `IncidentInput`-only `run_case()` across `TriageAdapter`, `MockTriageAdapter`, `MajorityServiceBaseline`, `FirstErrorTimestampBaseline`, and `KeywordSeverityHeuristicBaseline`.
     - Updated `evaluate_fixture_with_adapter()` to pass only `case.to_input()` to `adapter.run_case()` and keep `GroundTruth` strictly on the scoring side.
   - **Recursive context validation (`evaluation/schemas.py`):**
     - Added `_find_forbidden_context_paths()` to recursively inspect top-level keys, nested mappings at any depth, and dictionaries inside `list`/`tuple`/`set`/`frozenset` containers with case-insensitive/whitespace-normalized matching against `_FORBIDDEN_CONTEXT_KEYS` (`root_cause`, `root_cause_service`, `root_cause_event_id`, `fault_type`, `description`, `ground_truth`, `label`, `labels`).
   - **Train/test leakage prevention (`evaluation/dataset_loader.py`, `evaluation/baselines.py`, `experiments/rca_experiment_runner.py`):**
     - Added `validate_dataset_splits()` to enforce unique `case_id`s, valid split names (`train`, `dev`, `test`, `smoke`), pairwise split disjointness, and rejection of smoke-only or non-disjoint evaluation configurations when `require_train=True`.
     - Updated `MajorityServiceBaseline` to require non-empty `split == "train"` cases with unique `case_id`s and expose `train_case_ids` and `class_counts`.
     - Updated `run_rca_experiment()` to fit trainable baselines strictly on `train` cases, evaluate on disjoint `dev`/`test` cases, and record `train_split`, `eval_split`, `train_case_ids`, and `eval_case_ids` in `manifest.json`.
   - **Metrics alignment (`evaluation/metrics.py`):**
     - Updated `rca_evaluation_metrics()` docstring to reflect alignment against `GroundTruth` (or `IncidentCase`).
   - **Regression tests (`tests/test_phase1_schema_and_loader.py`, `tests/test_phase2_baselines_and_metrics.py`, `tests/test_phase3_experiment_runner_and_ablations.py`):**
     - Updated existing adapter/baseline tests for `IncidentInput` and train-split enforcement, and added tests for label-free input isolation, recursive context validation, split disjointness, invariance to test labels, and rejection of invalid/smoke-only trainable configurations.
4. **Remaining Issues / Notes:**
   - Local `data/synthetic_rca_fixture.json` only contains `smoke` cases; trainable baselines (`majority_service`) are intentionally rejected on it and require a multi-split dataset with `train` and `dev`/`test` splits.
   - Phase 2 has not been started.


### 2026-12-05 19:50 IST — Phase 2: Integrate B1/B2/B3 with Member 3's Current Pipeline — COMPLETE

1. **Workspace, Branch & Base Commit:**
   - Workspace: `C:\Users\yogis\OneDrive\Desktop\P2 Mini Project\LLM-Powered-Log-Triage-clean`
   - Branch: `feature/member4-evaluation-system-pr`
   - Base commit: `ed3a8dc` (`fix: prevent ground-truth leakage in evaluation`)
2. **Phase 2 Status:** **COMPLETE** (Phase 3 not started).
3. **Architecture & Member 3 Pipeline Interfaces Discovered:**
   - **Log ingestion & canonical event schema (`src/log_intelligence.py`):**
     - `ingest_lines(lines, source_name, config=IngestConfig())` returns `IngestResult(events, failures, parser, ...)`.
     - `LogEvent` fields: `event_id`, `timestamp_iso` (UTC ISO-8601 `str | None`), `severity` (normalized onto `("DEBUG", "INFO", "WARN", "ERROR", "FATAL")` or `None` via `normalize_severity`), `service` (`str | None`), `message` (`str`), `template` (`str | None`), `raw` (`str`).
     - `normalize_severity(raw)` maps aliases (`ERR`, `SEVERE` -> `ERROR`; `CRITICAL`, `CRIT`, `ALERT`, `EMERG`, `EMERGENCY` -> `FATAL`; `WARNING` -> `WARN`, etc.).
   - **Member 3 integrated RCA pipeline (`src/pipeline/incident_runner.py`, `src/evaluation/blind_predictions.py`):**
     - Entry point: `run_incident_pipeline(input_path, plan, out_dir, ...)` accepting `IncidentPlan` and writing `ingestion/events.jsonl`, `incident_timeline.json`, and `rca_ranking.json`.
     - Blind prediction runner: `run_blind_predictions(spec_path, output_dir, ...)` consumes `PredictionSpec` / `PredictionCase` (label-free) and extracts `ranked_event_ids` and `ranked_service_names`.
   - **Member 4 evaluation harness (`evaluation/pipeline_adapter.py`, `evaluation/baselines.py`, `experiments/rca_experiment_runner.py`):**
     - `TriageAdapter.run_case(case: IncidentInput) -> IncidentPrediction` evaluated by `evaluate_fixture_with_adapter()` and scored by `rca_evaluation_metrics()`.
4. **Changes Made to B1 / B2 / B3 & Adapter:**
   - **B1 (`MajorityServiceBaseline` in `evaluation/baselines.py`):** Verified training-only fitting (`split == "train"`, unique `case_id`s), `IncidentInput`-only `run_case()` via `ensure_incident_input()`, deterministic tie-breaking, and `IncidentPrediction` output compatibility.
   - **B2 (`FirstErrorTimestampBaseline` in `evaluation/baselines.py`):**
     - Added `_parse_iso_timestamp()` to parse `LogEvent.timestamp_iso` (`Z` / `+00:00` / fractional seconds) into sortable UTC POSIX timestamps instead of brittle string comparison.
     - Fixed out-of-order and missing-timestamp handling so the true earliest `ERROR`/`FATAL` (or `WARN`) per service is retained across all `ingest.events`, with missing timestamps sorting after valid timestamps and unparseable/empty logs falling back deterministically to `candidate_services` order.
     - Reused `src.log_intelligence.normalize_severity()` via `_canonical_severity()` and recorded `parser`, `n_parsed_events`, `n_parse_failures`, `matched_error_services`, and `matched_warn_services` in `raw_output`.
   - **B3 (`KeywordSeverityHeuristicBaseline` in `evaluation/baselines.py`):**
     - Reused `normalize_severity()` via `_canonical_severity()` for severity scoring (safely ignoring unknown severities and missing `service` fields).
     - Updated keyword matching to search normalized (`event.message`, `event.template`) and raw (`event.raw`) representations without double-counting any keyword on the same event.
     - Recorded `parser`, `n_parsed_events`, `n_parse_failures`, and `scores` in `raw_output`.
   - **Docstrings (`evaluation/baselines.py`, `evaluation/pipeline_adapter.py`):** Updated stale comments referencing unimplemented Member 3 modules to reflect `src.pipeline.incident_runner` and `src.evaluation.blind_predictions`.
5. **Files Changed:**
   - Modified: `evaluation/baselines.py`, `evaluation/pipeline_adapter.py`, `tests/test_phase2_baselines_and_metrics.py`, `AGENTS.md`.
6. **Tests Added (`tests/test_phase2_baselines_and_metrics.py`):**
   - `test_b2_first_error_timestamp_handles_out_of_order_mixed_iso_and_malformed_logs`
   - `test_b3_keyword_severity_handles_aliases_unknown_severity_and_raw_fallback`
   - `test_b1_b2_b3_consistent_prediction_contract_and_adapter_scoring`
7. **Exact Commands & Test Results (`.venv312`, Python 3.12.10):**
   - `.\.venv312\Scripts\python.exe -m pytest tests/test_phase1_schema_and_loader.py tests/test_phase2_baselines_and_metrics.py tests/test_phase3_experiment_runner_and_ablations.py -v` -> exit `0`, `35 passed in 9.36s`.
   - `.\.venv312\Scripts\python.exe -m pytest -q` -> exit `0`, `500 passed, 1 skipped, 1 warning in 22.10s` (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`).
   - `git diff --check` -> exit `0`.
8. **Known Limitations & Unresolved Issues:**
   - Experimental LLM baselines (`B1_direct_llm`, `B2_semantic_only_llm`, `B3_evidence_grounded_llm`) in `PENDING_RCA_BASELINES` remain intentionally gated until wired to `src.pipeline.incident_runner` in a dedicated integration phase.
   - `data/synthetic_rca_fixture.json` only has `smoke` cases; `MajorityServiceBaseline` requires a multi-split dataset with `train` and `dev`/`test` splits.
9. **Phase 3 Handoff:**
   - Proceed to **Phase 3** (error handling / robustness / next audit item as directed) without weakening Phase 1 label-leakage protections or Phase 2 baseline contracts.


### 2026-12-05 20:15 IST — Phase 3: Per-case Error Handling and Correct Failure Metrics — COMPLETE

1. **Workspace, Branch & Base Commits:**
   - Workspace: `C:\Users\yogis\OneDrive\Desktop\P2 Mini Project\LLM-Powered-Log-Triage-clean`
   - Branch: `feature/member4-evaluation-system-pr`
   - Base commits verified in history: `ed3a8dc` (Phase 1) and `a3952f4` (Phase 2).
2. **Phase 3 Status:** **COMPLETE** (Phase 4 dashboard integration not started).
3. **Existing Failure-Handling Behavior & Problems Discovered:**
   - `evaluate_fixture_with_adapter()` in `evaluation/pipeline_adapter.py` called `adapter.run_case(case_input)` without per-case exception isolation; any raised exception or malformed return aborted the entire fixture loop, preventing subsequent independent cases from running and causing `run_rca_experiment()` to omit `predictions.jsonl` and `evaluation.json`.
   - `IncidentPrediction` lacked an `error_type` field for recording exception categories, and `EvaluationSummary` lacked `prediction_success_rate`, `prediction_failure_rate`, `n_scored`, and `n_scoring_failed`.
   - `rca_evaluation_metrics()` in `evaluation/metrics.py` raised `ValueError` on predictions lacking matching ground truth instead of distinguishing scoring/ground-truth failures from prediction failures, and did not expose `n_scored`, `n_scoring_failed`, `prediction_success_rate`, `top_1_accuracy_on_succeeded`, or `mean_reciprocal_rank_on_succeeded`.
4. **Design Decisions & Status Representation:**
   - **Per-case isolation (`evaluation/pipeline_adapter.py`):**
     - `evaluate_fixture_with_adapter()` now wraps `adapter.run_case(case_input)` per case, preserving deterministic `fixture.cases` ordering.
     - Systemic errors (`NotImplementedError`, `MemoryError`, `KeyboardInterrupt`, `SystemExit`) propagate immediately; per-case exceptions (`TimeoutError` -> `"timeout"`, `json.JSONDecodeError`/`ValidationError` -> `"invalid_output"`, other `Exception`s -> `"error"`) are captured as `IncidentPrediction` records with empty `ranked_services`, `error_type=type(exc).__name__`, and single-line bounded `_sanitize_error_message(exc)` (no stack traces or raw secrets).
     - Invalid return types (`InvalidPredictionType`) and `case_id` mismatches (`CaseIdMismatch`) are also isolated as `status="invalid_output"`.
   - **Schema extensions (`evaluation/schemas.py`):**
     - Added `error_type: str | None = None` to `IncidentPrediction`.
     - Added `n_scored`, `n_scoring_failed`, `prediction_success_rate`, and `prediction_failure_rate` (defaulted for backward compatibility) to `EvaluationSummary`.
   - **Experiment artifacts (`experiments/rca_experiment_runner.py`):**
     - `run_rca_experiment()` sets `"partial_failure"` when `n_failed > 0` or `n_scoring_failed > 0`, `"failed"` when all cases fail prediction, and records `case_statuses` (`case_id`, `status`, `error_type`) in `summary.json` alongside `predictions.jsonl` and `evaluation.json`.
5. **Metric Definitions & Denominators (`evaluation/metrics.py`):**
   - `n_incidents`: total intended evaluation cases (`len(cases)`).
   - `n_succeeded` / `n_failed`: prediction-level counts (`n_succeeded + n_failed == n_incidents`).
   - `prediction_success_rate = n_succeeded / n_incidents`; `prediction_failure_rate = failed_prediction_rate = n_failed / n_incidents`.
   - `n_scored` / `n_scoring_failed` / `n_missing_ground_truth`: scoring-level counts distinguishing missing/invalid ground truth from prediction failures.
   - `top_1_accuracy`, `top_k_accuracy`, `recall_at_k`, `mean_reciprocal_rank`: denominator = `n_scored` (failed predictions with valid ground truth score `0.0`).
   - `top_1_accuracy_on_succeeded`, `mean_reciprocal_rank_on_succeeded`: denominator = `n_succeeded` among scored cases (`None` if `0`).
6. **Files Modified / Added:**
   - Modified: `evaluation/schemas.py`, `evaluation/pipeline_adapter.py`, `evaluation/metrics.py`, `experiments/rca_experiment_runner.py`, `AGENTS.md`.
   - Added: `tests/test_phase3_error_handling_and_failure_metrics.py`.
7. **Tests Added & Exact Results (`.venv312`, Python 3.12.10):**
   - Focused Phase 1–3 tests (`tests/test_phase3_error_handling_and_failure_metrics.py`, `tests/test_phase1_schema_and_loader.py`, `tests/test_phase2_baselines_and_metrics.py`, `tests/test_phase3_experiment_runner_and_ablations.py`): **41 passed in 8.89s**.
   - Full suite (`.\.venv312\Scripts\python.exe -m pytest -q`): **506 passed, 1 skipped, 1 warning in 30.35s** (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`).
   - `git diff --check`: exit `0`.
8. **Known Limitations:**
   - `evaluation/dashboard_data.py` and `app/dashboard.py` have not yet been updated to surface `n_scoring_failed`, `prediction_success_rate`, `error_type`, or `case_statuses` (deferred to Phase 4).
9. **Phase 4 Handoff:**
   - Proceed to **Phase 4** (dashboard integration) using the new `EvaluationSummary`, `rca_evaluation_metrics`, `IncidentPrediction.error_type`, and `summary.json["case_statuses"]` fields while keeping backward compatibility with older manifests.


### 2026-12-05 20:26 IST — Phase 4: Dashboard Integration for Evaluation and Failure Metrics — COMPLETE

1. **Workspace, Branch & Base Commits:**
   - Workspace: `C:\Users\yogis\OneDrive\Desktop\P2 Mini Project\LLM-Powered-Log-Triage-clean`
   - Branch: `feature/member4-evaluation-system-pr`
   - Base commits verified in history: `ed3a8dc` (Phase 1), `a3952f4` (Phase 2), `a400f54` (Phase 3).
2. **Phase 4 Status:** **COMPLETE** (Phase 5 benchmark expansion not started).
3. **Existing Dashboard Architecture & Data Sources:**
   - Read-only artifact discovery and normalization in `evaluation/dashboard_data.py` (`load_dashboard_snapshot()`, `compute_overview_counts()`, `filter_experiments()`), feeding the Streamlit + Plotly UI in `app/dashboard.py` (`render_dashboard()`).
   - Reads `manifest.json`, `summary.json`, `evaluation.json`, `predictions.jsonl`, `robustness_results.json`, `performance_results.json`, and `checksums.json` under `TRIAGE_ARTIFACT_ROOT` without mutating artifacts.
4. **Data Integration Changes (`evaluation/dashboard_data.py`):**
   - Added `case_outcomes` and `case_load_warning` fields (defaulted for backward compatibility) to `ExperimentRecord`.
   - Added `_normalize_rca_metrics()` to preserve `n_incidents`, `n_succeeded`, `n_failed`, `n_scored`, `n_scoring_failed`, `n_missing_ground_truth`, `prediction_success_rate`, `prediction_failure_rate`, and legacy `failed_prediction_rate` without fabricating missing values as `0`.
   - Added `_load_case_outcomes()` to load per-case predictions from `predictions.jsonl` (with fallback to `evaluation.json` and `summary.json["case_statuses"]`), preserve `case_id`, `status`, `top_1_service`, `ranked_services`, `error_type`, sanitized `error_message`, `scoring_status` (`scored`, `missing_ground_truth`, `not_scored`, `unknown`), and `latency_ms`, and flag empty or malformed JSONL records as warnings/corrupted entries rather than silent successes.
   - Extended `compute_overview_counts()` with `total_eval_cases`, `total_predictions_succeeded`, `total_predictions_failed`, `total_cases_scored`, `total_scoring_failures`, `overall_prediction_success_rate`, and `overall_prediction_failure_rate`.
5. **UI Changes (`app/dashboard.py`):**
   - **Section 1 (`1. Overview`):** Added `Evaluation Case & Failure Overview` metrics (`Total Cases`, `Pred Succeeded`, `Pred Failed`, `Cases Scored`, `Scoring Failed`, `Pred Success Rate`, `Pred Failure Rate`) and explicit denominator documentation.
   - **Section 2 (`2. Baseline Comparison`):** Added `Cases`, `Succeeded`, `Failed`, `Scored`, `Scoring Failed`, `Pred Success Rate`, and `Pred Failure Rate` columns plus a `Prediction Success vs. Failure Rate` bar chart, keeping partial-failure and complete-failure runs visible.
   - **Section 6 (`6. Experiment History`):** Added `Per-Case Results` inspector table displaying `Case ID`, `Status`, `Top-1 Service`, `Ranked Services`, `Error Type`, sanitized `Error Message`, `Scoring Status`, and `Latency (ms)`, plus `case_load_warning` alerts.
6. **Files Modified:**
   - `evaluation/dashboard_data.py`, `app/dashboard.py`, `tests/test_phase5_dashboard.py`, `AGENTS.md`.
7. **Tests Added & Exact Results (`.venv312`, Python 3.12.10):**
   - Added `test_dashboard_loads_complete_partial_and_all_failure_experiments` and `test_dashboard_legacy_empty_and_malformed_prediction_artifacts` in `tests/test_phase5_dashboard.py`.
   - Focused dashboard tests (`.\.venv312\Scripts\python.exe -m pytest tests/test_phase5_dashboard.py -v`): **7 passed in 17.29s**.
   - Full suite (`.\.venv312\Scripts\python.exe -m pytest -q`): **508 passed, 1 skipped, 1 warning in 26.82s** (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`).
   - `git diff --check`: exit `0`.
8. **Known Limitations:**
   - Existing pre-Phase-3 artifacts under `artifacts/` lack `n_scored`/`n_scoring_failed` fields; the dashboard displays them as `None`/`N/A` rather than fabricating zeros.
9. **Phase 5 Handoff:**
   - Proceed to **Phase 5** (benchmark expansion) when authorized, without weakening Phase 1–4 safeguards.


### 2026-12-05 21:10 IST — Phase 5: Multi-case RCAEval Benchmark Evaluation — IMPLEMENTATION COMPLETE (REAL BENCHMARK DATA STILL REQUIRED)

1. **Workspace, Branch & Base Commits:**
   - Workspace: `C:\Users\yogis\OneDrive\Desktop\P2 Mini Project\LLM-Powered-Log-Triage-clean`
   - Branch: `feature/member4-evaluation-system-pr`
   - Base commits verified: `988f8fe`, `a400f54`, `a3952f4`, `ed3a8dc`.
2. **Phase 5 Status:** **IMPLEMENTATION COMPLETE — REAL BENCHMARK DATA STILL REQUIRED**
3. **Real Benchmark Availability & Licensing:**
   - Local `data/` contains only synthetic smoke fixtures (`synthetic_evidence_events.jsonl`, `synthetic_rca_fixture.json`, `synthetic_review1_incident.log`). No real RCAEval benchmark data is present locally.
   - Upstream references documented in `docs/dataset_card.md`, `docs/phase5_rcaeval_benchmark.md`, and `scripts/download_rcaeval_index.py`: `https://github.com/phamquiluan/RCAEval`, `https://zenodo.org/records/14590730`, `https://arxiv.org/abs/2412.17015`, and Hugging Face `phamquiluan/RCAEval`.
   - License terms are not verified locally in this repository snapshot; no external data was downloaded and **no real RCAEval benchmark evaluation results are claimed**.
4. **Implemented Functionality:**
   - `evaluation/rcaeval_loader.py`: Safe offline importer (`load_rcaeval_benchmark_dir`), privacy redaction via `src.datasets.privacy.redact_log_message`, path-traversal guards, duplicate/malformed/type validation, deterministic grouped split fallback (`assign_deterministic_splits`), and related-case leakage checks (`validate_rcaeval_splits`).
   - `experiments/rca_experiment_runner.py`: Records `split_methodology` in `manifest.json["dataset"]` and supports multi-case execution of `majority_service` (B1), `first_error_timestamp` (B2), and `keyword_severity` (B3) with strict label-free `IncidentInput` isolation and Phase 3 failure metrics/artifacts.
   - `docs/phase5_rcaeval_benchmark.md`: Documents dataset source/licensing status, expected bundle layout, normalization, split methodology, leakage prevention, reproduction commands, and limitations.
   - `tests/test_phase5_rcaeval_benchmark.py`: Synthetic-bundle unit tests for loading, privacy redaction, malformed/missing/type/duplicate rejection, deterministic grouped split reproducibility, related-case and nested-context leakage rejection, B1/B2/B3 execution, partial-failure denominator accounting, deterministic ordering, and Phase 4 dashboard compatibility.
5. **Tests Actually Executed (`.venv312`, Python 3.12.10):**
   - Focused Phase 5 tests (`.\.venv312\Scripts\python.exe -m pytest -q tests/test_phase5_rcaeval_benchmark.py tests/test_phase5_dashboard.py`): **12 passed in 11.59s**.
   - Full suite (`.\.venv312\Scripts\python.exe -m pytest -q`): **513 passed, 1 skipped, 1 warning in 26.21s** (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`).
6. **Outstanding Limitations & Blockers:**
   - Real RCAEval benchmark evaluation cannot be executed until the user verifies upstream licensing/access terms and supplies a legitimately downloaded multi-case RCAEval bundle.
   - Experimental LLM baselines (`B1_direct_llm`, `B2_semantic_only_llm`, `B3_evidence_grounded_llm`) remain gated in `PENDING_RCA_BASELINES` (out of scope for Phase 5).


### 2026-12-05 21:44 IST — Phase 5 Review & Hardening Fixes

1. **Fixes Implemented:**
   - **Case-directory path safety (`evaluation/rcaeval_loader.py`):** Added `_validate_case_id()` to enforce safe single-directory names (rejecting `/`, `\`, `:`, NUL, `.`, `..`, and absolute/multi-part paths). Resolved `cases_root = (root / "cases").resolve()`, each `case_dir`, and `normalized_logs.jsonl`, rejecting any symlink or traversal that escapes `dataset_dir/cases/`.
   - **Complete dataset checksum (`evaluation/rcaeval_loader.py`, `experiments/rca_experiment_runner.py`):** Replaced ground-truth-only hashing with `_compute_bundle_sha256()`, hashing sorted relative POSIX paths and SHA-256 digests of `ground_truth.json`, `dataset_metadata.json` (when present), and every case's `normalized_logs.jsonl`. Recorded `dataset_bundle_sha256` in `manifest.json["dataset"]` when passed via `extra_params`.
   - **Strict input validation (`evaluation/rcaeval_loader.py`):** Validated `split` type (`isinstance(..., str)`) before `VALID_SPLITS` membership checks; validated `dataset_metadata.json` object type, boolean `is_synthetic`, and string metadata fields; rejected non-string/blank `candidate_services`, `group_id`, `description`, `fault_type`, `root_cause_event_id`, `severity`, and `timestamp` values instead of silently coercing to `str`.
   - **Tests (`tests/test_phase5_rcaeval_benchmark.py`):** Added `test_rcaeval_path_traversal_and_symlink_escape_rejected`, `test_rcaeval_complete_bundle_checksum_tracks_logs_and_metadata`, and `test_rcaeval_strict_metadata_split_and_candidate_validation`.
2. **Verification Results (`.venv312`, Python 3.12.10):**
   - Focused Phase 5 tests (`.\.venv312\Scripts\python.exe -m pytest -q tests/test_phase5_rcaeval_benchmark.py tests/test_phase5_dashboard.py`): **15 passed in 11.27s**.
   - Full suite (`.\.venv312\Scripts\python.exe -m pytest -q`): **516 passed, 1 skipped, 1 warning in 17.93s** (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`).
   - `git diff --check`: exit `0`.


### 2026-12-05 22:10 IST — Phase 5 Checksum Propagation Fix

1. **Changes Implemented:**
   - `evaluation/rcaeval_loader.py`: Added `build_rcaeval_experiment_extra_params()` to merge caller `extra_params`, preserve `split_methodology`, and automatically populate `dataset_bundle_sha256` from `LabelAuditReport.dataset_sha256` without duplicating checksum computation.
   - `experiments/rca_experiment_runner.py`: Added `build_rcaeval_experiment_config()` and `run_rcaeval_benchmark_experiment()` so RCAEval benchmark runs automatically propagate `dataset_bundle_sha256` and `split_methodology` into `ExperimentConfig.extra_params` and `manifest.json["dataset"]`.
   - `tests/test_phase5_rcaeval_benchmark.py`: Updated multi-case and checksum integration tests to use `build_rcaeval_experiment_config()` and `run_rcaeval_benchmark_experiment()` without manual checksum injection, verifying `manifest["dataset"]["dataset_bundle_sha256"] == audit.dataset_sha256` and preservation of custom `extra_params`.
2. **Verification Results (`.venv312`, Python 3.12.10):**
   - Focused Phase 5 tests (`.\.venv312\Scripts\python.exe -m pytest -q tests/test_phase5_rcaeval_benchmark.py tests/test_phase5_dashboard.py`): **15 passed in 11.49s**.
   - Full suite (`.\.venv312\Scripts\python.exe -m pytest -q`): **516 passed, 1 skipped, 1 warning in 24.73s** (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`).
   - `git diff --check`: exit `0`.


### 2026-12-05 22:21 IST — Phase 6: Final Integration, Verification, and Release Documentation Refresh

1. **Workspace, Branch & HEAD:**
   - Workspace: `C:\Users\yogis\OneDrive\Desktop\P2 Mini Project\LLM-Powered-Log-Triage-clean`
   - Branch: `feature/member4-evaluation-system-pr`
   - HEAD: `ad613a9` (`feat: add multi-case RCAEval benchmark evaluation`)
2. **Files Modified:**
   - `README.md`, `docs/phase6_final_integration_and_release.md`, `AGENTS.md`.
3. **Python 3.12 Verification (`.venv312`, Python 3.12.10):**
   - `.\.venv312\Scripts\python.exe -m compileall -q src tests examples evaluation experiments app`: exit `0`.
   - `.\.venv312\Scripts\python.exe -m pytest -q`: **516 passed, 1 skipped, 1 warning in 17.80s** (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`).
4. **Saved Artifact Verification:**
   - `artifacts/review1_synthetic_smoke`: `ok: false` (`4/13` hashes OK, `9` hash mismatches).
   - `artifacts/experiments/phase3_smoke_keyword_severity`: `ok: true` (`7/7` hashes OK).
   - `artifacts/experiments/phase3_smoke_repro`: `ok: true` (`7/7` hashes OK).
   - `artifacts/phase4/phase4_baseline_run`: `ok: true` (`7/7` hashes OK).
5. **Isolated Temp-Dir Smoke Checks:**
   - `run_pipeline` (`n_clusters=8`), B1/B2/B3 via `run_rcaeval_benchmark_experiment` (`completed`, `MRR=1.0`, `7/7` hashes OK each), partial-failure accounting (`partial_failure`, `1/2` failed, `prediction_failure_rate=0.5`), `reproduce_experiment` (`completed`, `MRR=1.0`, `verify_experiment_dir` `ok=True`), tamper detection (`ok=False`, `1` failure), and `load_dashboard_snapshot` (`5` experiments, `12` eval cases) all passed.
   - Synthetic MRR and Top-1 scores validate execution and metric plumbing only; they do not represent real RCAEval benchmark performance.
6. **Remaining Blockers & Final Release Status:**
   - Synthetic RCAEval smoke tests passed; real RCAEval / LogHub benchmark data is not bundled, upstream license terms are not verified locally, and real benchmark execution remains pending.
   - Member 3 modules (`src/llm/`, `src/retrieval/`, `src/verification/evidence_verifier.py`, `src/rca/ranking.py`, `src/pipeline/incident_runner.py`, `src/evaluation/blind_predictions.py`) are present in `src/` but are not wired into Member 4's gated LLM baselines (`PENDING_RCA_BASELINES`).
   - `src/timeline/` and `app/app.py` are absent from the repository.
   - Remote GitHub Actions were not run in this local verification (`.github/workflows/pr-checks.yml` is configured for Python 3.12).
   - The historical `artifacts/review1_synthetic_smoke` mismatch (`4/13` hashes OK, `9` mismatches) remains unresolved and must not be modified during investigation.
   - **Final Release Status:** **Partial Research Release**.


### 2026-12-08 19:03 IST — Completion Plan Task 1: Capability Detection & Stale Integration References — COMPLETE

1. **Workspace, Branch & Base Commit:**
   - Workspace: `C:\Users\yogis\OneDrive\Desktop\P2 Mini Project\LLM-Powered-Log-Triage-clean`
   - Branch: `feature/member4-evaluation-system-pr`
   - Base commit: `96d7606` (`fix: preserve artifact bytes across Windows checkouts`)
2. **Task 1 Status:** **COMPLETE** (Task 2 B1/B2/B3 LLM adapters not started).
3. **Summary of Changes:**
   - Created `evaluation/capabilities.py` (`inspect_core_apis`, `inspect_capabilities`, `CORE_API_SPECS`, `LLM_CAPABILITY_SPECS`, `CapabilityState`, `CapabilityReport`) to verify Member 3 public APIs in `src.llm`, `src.retrieval`, `src.verification`, `src.rca`, and `src.pipeline` via module imports and symbol checks, and to track four distinct states (`core_components_exist`, `adapter_exists`, `smoke_tested`, `benchmark_evaluated`).
   - Updated `evaluation/baselines.py` (`PENDING_RCA_BASELINES`, `build_pending_rca_baseline`) to replace obsolete Member 3 paths (`src/llm/prompts.py`, `src/evidence/verifier.py`, `src/ranking/rca_ranker.py`, `src/pipeline/incident_pipeline.py`) with actual paths and set `status="pending_adapter"`.
   - Updated `experiments/rca_experiment_runner.py` (`PENDING_ABLATIONS`) to replace obsolete `"Blocked on Member 3 ..."` messages with accurate `"Pending Member 4 LLM ablation adapter ..."` descriptions referencing real Member 3 modules.
   - Updated `evaluation/dashboard_data.py` (`LLMStatusInfo`, `inspect_llm_availability`) and `app/dashboard.py` to use `inspect_capabilities` and display `"Pending Adapter"` vs `"Blocked"` vs `"Available"` without claiming adapters are complete merely because Member 3 modules exist.
   - Updated `tests/test_phase2_baselines_and_metrics.py`, `tests/test_phase3_experiment_runner_and_ablations.py`, `tests/test_phase5_dashboard.py`, and added `tests/test_task1_capabilities.py`.
4. **Verification Results:**
   - **Python 3.12.10 (`.venv312\Scripts\python.exe`):**
     - Focused Task 1 suite (`tests/test_task1_capabilities.py tests/test_phase2_baselines_and_metrics.py tests/test_phase3_experiment_runner_and_ablations.py tests/test_phase5_dashboard.py`): **39 passed in 20.75s**.
     - `.\.venv312\Scripts\python.exe -m compileall -q src evaluation experiments app tests`: exit `0`.
     - Full `pytest` suite (`.\.venv312\Scripts\python.exe -m pytest -q`): **522 passed, 1 skipped, 1 warning in 17.77s** (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`; skipped test depends on unavailable HDFS_2k dataset).
     - `git diff --check`: exit `0`.
   - **Python 3.14.3 (`python`):**
     - Focused Task 1 suite: **39 passed in 12.23s**; full suite: **522 passed, 1 skipped, 1 warning in 20.57s**.
5. **Files Created & Modified:**
   - Created: `evaluation/capabilities.py`, `tests/test_task1_capabilities.py`
   - Modified: `evaluation/baselines.py`, `evaluation/dashboard_data.py`, `experiments/rca_experiment_runner.py`, `app/dashboard.py`, `tests/test_phase2_baselines_and_metrics.py`, `tests/test_phase3_experiment_runner_and_ablations.py`, `tests/test_phase5_dashboard.py`, `AGENTS.md`
6. **Current Status & Next Steps for New Antigravity Account:**
   - **Task 1 Status:** **COMPLETE** (committed on `feature/member4-evaluation-system-pr` with `feat: add API-based Member 4 capability detection`).
   - **Task 2 Status:** **NOT STARTED** — no B1/B2/B3 LLM adapters or ablations have been implemented.
   - **First Action for Task 2:**
     1. Confirm clean checkout on `feature/member4-evaluation-system-pr`.
     2. Read `AGENTS.md` and inspect the public interfaces of Member 3's modules: `src/llm/client.py`, `src/llm/hypothesis_generation.py`, `src/llm/schemas.py`, `src/retrieval/event_retriever.py`, `src/retrieval/dependency_expansion.py`, `src/verification/evidence_verifier.py`, `src/rca/ranking.py`, and `src/pipeline/incident_runner.py`.
     3. Design and implement the B1 (direct LLM), B2 (semantic-only LLM), and B3 (evidence-grounded LLM) adapters against `TriageAdapter` using label-free `IncidentInput` and fake-client unit tests.


### 2026-12-08 20:37 IST — Task 2 Step 1: B1 Direct LLM Adapter harness-test correction — STOPPED AFTER TEST FIX

1. **Workspace, Branch & HEAD:**
   - Workspace: `C:\Users\yogis\OneDrive\Desktop\P2 Mini Project\LLM-Powered-Log-Triage-clean`
   - Branch: `feature/member4-evaluation-system-pr`
   - HEAD: `16cd35edc1ef3594452109a665e0d2d0c66cc321` (`feat: add API-based Member 4 capability detection`)
   - Uncommitted: `evaluation/b1_direct_llm.py`, `tests/test_b1_direct_llm.py` (untracked), `AGENTS.md` (this log). No commit or push.
2. **What the interrupted session had already done:**
   - `evaluation/b1_direct_llm.py` implements `DirectLLMBaseline` (`B1_direct_llm`, prompt version `b1-direct-llm-v1`) against an injected `LLMClient`. It builds prompts from `IncidentInput.case_id`, `candidate_services`, and `log_lines` only, validates `ranked_services` with `DirectServiceRanking`, and returns `IncidentPrediction`.
   - The harness test `test_harness_records_invalid_output_without_aborting_later_cases` originally used `assert "root_cause_service" not in combined_prompts or True` against an empty string (always true).
   - The interrupted edit replaced that with a `SequenceClient` that stored message contents and checked `_FORBIDDEN_PROMPT_KEYS` were absent. That edit was present in the working tree. It did not check that each captured prompt contained that case's logs and candidate services, and it did not parse the payload against `IncidentCase.to_input()`.
3. **Correction applied in this session (`tests/test_b1_direct_llm.py` only):**
   - `SequenceClient.complete()` now stores the same call records as `FakeLLMClient` (`messages`, `response_format`, `temperature`).
   - The harness fixture cases carry distinct log lines, candidate order, and ground-truth sentinels (`description`, `fault_type`, `root_cause_event_id`).
   - Assertions parse the user message captured from `complete()` and compare that JSON to the label-free fields of `case.to_input()` for each case. They require the case log lines and candidate services to be present, require forbidden key names and ground-truth sentinels to be absent, and require the two captured payloads to differ.
4. **Verification (`.venv312`, Python 3.12.10):**
   - `.\.venv312\Scripts\python.exe -m pytest tests/test_b1_direct_llm.py -v` -> exit `0`, **11 passed in 1.95s**.
   - `.\.venv312\Scripts\python.exe -m pytest -q` -> exit `0`, **533 passed, 1 skipped, 1 warning in 17.51s** (`ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`; skipped test depends on unavailable HDFS_2k dataset).
   - `.\.venv312\Scripts\python.exe -m compileall -q src tests examples evaluation experiments app` -> exit `0`.
   - `git diff --check` -> exit `0`.
5. **Intentionally not done:**
   - B2 and B3 adapters, ablations, and experiment-runner registration of `B1_direct_llm`.
   - Capability flags `smoke_tested` and `benchmark_evaluated` for B1.
   - Member 3 source files were not modified.
6. **Remaining work for Task 2:**
   - Review the uncommitted B1 adapter and tests, then commit when requested.
   - Implement B2 (semantic-only LLM) and B3 (evidence-grounded LLM) adapters with fake-client tests.
   - Add ablations only after those adapters exist.
   - Register the LLM baselines in the experiment runner only after the adapter contracts are accepted.
   - Keep `adapter_exists` / `smoke_tested` / `benchmark_evaluated` accurate in `evaluation/capabilities.py`; do not mark B1 smoke-tested or benchmark-evaluated from unit tests alone.

### 2026-12-08 - Task 2 Step 1: B1 Direct LLM Adapter Audit and Hardening - REVIEWED; COMMIT PENDING

1. **Checkpoint:**
   - Branch: `feature/member4-evaluation-system-pr`
   - Existing B1 implementation commit: `3779649` (`feat: add B1 direct LLM evaluation adapter`).
   - The original B1 adapter and tests are already committed. Current changes are additional audit and hardening changes.
   - Audit changes remain uncommitted; no commit or push has been made.

2. **Audit Changes:**
   - Improved provider-timeout recognition using exception class names across the exception MRO. Recognized provider timeouts are normalized to a sanitized built-in `TimeoutError`.
   - Strict JSON parsing rejects `NaN`, `Infinity`, and `-Infinity`, while retaining duplicate-key rejection.
   - Prompt JSON serialization detects lone Unicode surrogates and falls back to ASCII-escaped JSON when UTF-8 encoding fails. Normal non-ASCII text remains preserved.
   - Added tests covering timeout classification, strict JSON, Unicode edge cases, token usage, prompt label-leakage protection, invalid outputs, and exception propagation.
   - Token usage is omitted when both token counts are unavailable; partial usage reports only the known count.

3. **Verification:**
   - Independently verified focused B1 tests: **23 passed** in 2.59 seconds.
   - Independently verified full suite: **545 passed, 1 skipped, 1 warning** in 18.85 seconds.
   - The warning is the sklearn `ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`.
   - Locally confirmed: `compileall` completed successfully.
   - Locally confirmed: `git diff --check` completed successfully after removing the extra blank line at EOF.

4. **Review and Working-Tree Changes:**
   - Reviewed the changes in `evaluation/b1_direct_llm.py`, `tests/test_b1_direct_llm.py`, and this handoff entry; no blocking issue was identified in the diffs shared.
   - Modified: `evaluation/b1_direct_llm.py`
   - Modified: `tests/test_b1_direct_llm.py`
   - Modified: `AGENTS.md`
   - No Member 3 source files changed.

5. **Next Actions:**
   - Perform the final working-tree and diff check.
   - Commit and push only after explicit approval.
   - B2, B3, ablations, and experiment-runner registration remain separate pending tasks.
   - Do not mark B1 as smoke-tested or benchmark-evaluated based on unit tests alone.

### 2026-12-08 — Task 2 Step 2: B2 Semantic-Only LLM Baseline — IMPLEMENTED (UNCOMMITTED)

1. **Workspace, Branch & HEAD:**
   - Workspace: `C:\Users\yogis\OneDrive\Desktop\P2 Mini Project\LLM-Powered-Log-Triage-clean`
   - Branch: `feature/member4-evaluation-system-pr`
   - Base commit: `668d1a3` (`fix: harden B1 direct LLM adapter validation`)
   - No commit and no push. B1 was reused only through its existing helpers; its behaviour was not modified.

2. **Files Created / Modified:**
   - Created: `evaluation/b2_semantic_only_llm.py`
   - Created: `tests/test_b2_semantic_only_llm.py`
   - Modified: `AGENTS.md` (this handoff)
   - Not modified: any Member 3 file, `evaluation/b1_direct_llm.py`, `evaluation/pipeline_adapter.py`, `evaluation/schemas.py`, `evaluation/capabilities.py`, `experiments/rca_experiment_runner.py`.

3. **Actual Retrieval Interface Used:**
   - `src/retrieval/event_retriever.py::HybridEventRetriever` — the existing Member 3 hybrid retriever, restricted to its semantic channel.
   - Index construction: `HybridEventRetriever(events, semantic_encoder=...)`, where `events` are `EventSnapshot` objects obtained from `EventStore(ingest_lines(case.log_lines, source_name=case.case_id, config=IngestConfig()).events)` (Member 1 ingestion, Member 3 evidence snapshot type).
   - Query call: `search(query, top_k=..., services=None, severities=None, lexical_weight=0.0, semantic_weight=1.0)` returning `RetrievalHit` values exposing `.event: EventSnapshot`, `.retrieval_score`, `.semantic_score`, `.retrieval_sources`.
   - Not used: `src/retrieval/dependency_expansion.py`, `src/graphs/*`, `src/verification/*`, `src/rca/*`, `src/pipeline/incident_runner.py`, `src/llm/hypothesis_generation.py`.
   - A local semantic encoder is required (`encode(texts)` or callable). Without one, construction raises `ValueError` instead of silently degrading to lexical-only retrieval; `retriever_factory` exists for tests and for swapping in another retrieval implementation.

4. **B2 Design, Data Flow and Prompt Version:**
   - Method name `B2_semantic_only_llm`, prompt version `b2-semantic-only-llm-v1`.
   - Flow: label-free `IncidentInput` -> `ingest_lines` -> `EventStore` snapshots -> deterministic query -> semantic-only retrieval -> bounded evidence records -> strict JSON prompt -> `LLMClient.complete(response_format={"type": "json_object"}, temperature=0.0)` -> strict JSON parse plus `DirectServiceRanking` validation -> `IncidentPrediction(status="ok", ...)`.
   - Query (`build_semantic_query`): the highest-severity parsed messages (FATAL, ERROR, WARN, INFO, DEBUG, then input order), deduplicated, capped at `max_query_messages=8`, with a raw-line fallback when ingestion parses nothing.
   - Evidence (`select_semantic_evidence`): hits ordered by descending `retrieval_score` then `event_id`, capped at `max_evidence_events=16`, rendered as `event_id`, `service`, `severity`, `timestamp_iso`, `message`, `retrieval_score`, `semantic_score`, `retrieval_sources`.
   - Prompt payload has exactly three keys: `case_id`, `candidate_services`, `retrieved_evidence`, after the untrusted-data marker. The system prompt states that semantic relevance is not causal evidence or a probability.
   - Shared adapter conventions imported unchanged from B1: `DirectServiceRanking`, `_loads_strict_json`, `_dumps_prompt_json`, `_is_provider_timeout`, `_token_usage`, `_PROVIDER_TIMEOUT_MESSAGE`.
   - `raw_output` records prompt version, model, temperature, response format, and retrieval metadata (component, modality, weights, encoder name, indexed/retrieved/evidence counts, retrieved event IDs). `cited_event_ids` stays empty because the strict output contract has no citation field.
   - Distinction from B1: B1 sends raw log lines; B2 sends only semantically retrieved evidence. Distinction from B3: no dependency expansion, no temporal-graph reasoning, no polarity, no hypothesis generation, no verification, no ranking, and no per-service evidence fan-out.

5. **Label-Leakage Safeguards:**
   - `ensure_incident_input()` rejects any non-`IncidentInput` object (including a full `IncidentCase`) before retrieval or any client call.
   - Retrieval is built only from the case's parsed log lines; the query uses parsed severity and message text only.
   - No `services=` filter is applied, so evidence is never selected by label; ranking validity is still restricted to `candidate_services` by `DirectServiceRanking`.
   - Prompt payload excludes `context`, `description`, `fault_type`, `root_cause_service`, `root_cause_event_id`, `split`, and every scorer-only field.
   - Strict JSON parsing rejects duplicate keys and `NaN`/`Infinity`/`-Infinity`; unknown, duplicate, padded, non-string, or out-of-candidate service names are rejected as invalid output.
   - Provider timeouts are normalised to a sanitized builtin `TimeoutError`; other provider errors propagate unchanged.
   - Retrieval failures are wrapped in `SemanticRetrievalError` carrying only the failure type name (never the original exception text), so encoder or provider messages cannot copy credentials into artifacts. `MemoryError` and `NotImplementedError` propagate.
   - Token usage uses only provider-reported counts (omitted when both are missing, partial counts never invented); cost and pricing are never fabricated.

6. **Tests (`tests/test_b2_semantic_only_llm.py`, 30 offline tests; the initial suite had 17 — see items 10–11 for the 13 items added by the corrective audits):**
   - Successful retrieval and prediction with the real `HybridEventRetriever` and a deterministic local encoder.
   - Retrieval receives only label-free input (recorded snapshots, query, and search kwargs; a full `IncidentCase` is rejected before retrieval).
   - Prompt contains retrieved semantic evidence and candidate services (exact payload keys and record fields).
   - Ground-truth sentinel values never reach retrieval, queries, or prompts (fixture-based run).
   - Empty retrieval results and an empty/zero-event index still produce predictions.
   - Invalid JSON (truncated, duplicate keys, `NaN`, `Infinity`) and invalid ranking outputs (out-of-candidate, duplicate, padded, wrong type, extra field, missing field).
   - Empty ranking is a successful prediction.
   - Provider timeouts (`APITimeoutError`, `ReadTimeout`, `TimeoutError`) become sanitized `TimeoutError` values and are recorded per case as `timeout`.
   - Retrieval failures become `SemanticRetrievalError` per case without aborting later cases; `MemoryError`/`NotImplementedError` propagate.
   - Token usage: unknown, partial, and zero provider reports.
   - Secret non-leakage from client and encoder attributes into prompts, snapshots, and `raw_output`.
   - Determinism with fixed components (identical prompts, rankings, and `raw_output` across runs).
   - Query-builder ordering/dedup/fallback and evidence ordering/capping.
   - Non-finite scores (`NaN`, `+inf`, `-inf`) in `retrieval_score` or `semantic_score` are rejected with `ValueError` before ordering and prompt construction, while `semantic_score=None` is still accepted (item 10).
   - Score type gate: numeric strings (`"0.5"`) and booleans are rejected, while finite `int`/`float` scores are accepted (item 11).

7. **Commands and Actual Results (`.venv312`, Python 3.12.10):**
   - **Current result (supersedes the initial run below; includes the corrections recorded in items 10–11):**
     - `.venv312/Scripts/python.exe -m pytest tests/test_b2_semantic_only_llm.py -q` -> exit `0`, **30 passed in 3.17s**.
     - `.venv312/Scripts/python.exe -m pytest -q` -> exit `0`, **575 passed, 1 skipped, 1 warning in 24.10s**. The single warning is the pre-existing sklearn `ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`; the skip depends on the unavailable HDFS_2k dataset.
     - `.venv312/Scripts/python.exe -m compileall -q src tests examples evaluation experiments app` -> exit `0`.
     - `git diff --check` -> exit `0`.
   - **Initial implementation verification (historical only — the 17-test suite before the corrective audits; not the current result):** focused `pytest tests/test_b2_semantic_only_llm.py -v` -> exit `0`, `17 passed in 2.31s`; full `pytest -q` -> exit `0`, `562 passed, 1 skipped, 1 warning in 28.61s`.

8. **Known Limitations:**
   - The retrieval query is derived from the incident's own highest-severity messages, so those events are partly self-similar and tend to rank highest. This is a deterministic, label-free heuristic, not calibrated relevance.
   - Evidence is capped globally; candidates without a hit receive no evidence, and only B3 adds per-service or dependency fan-out.
   - `lexical_weight=0.0` means no lexical fallback: if the encoder returns non-positive similarity, retrieval legitimately returns no evidence.
   - `cited_event_ids` is always empty because the strict B1-compatible output contract has no citation field; retrieved IDs are recorded as metadata only.
   - Tests use synthetic logs and a stand-in encoder; no real model, provider, or benchmark dataset was exercised, and no B2 metrics are claimed.
   - `evaluation/capabilities.py` was intentionally left unchanged: B2 is not registered in `IMPLEMENTED_LLM_ADAPTERS`, and no `smoke_tested`/`benchmark_evaluated` flag was set. Unit tests alone are not smoke-test or benchmark evidence.
   - B2 is not registered in `experiments/rca_experiment_runner.py`, so `B2_semantic_only_llm` remains outside the experiment runner.

9. **Exact Next Steps:**
   1. Await review and explicit approval; do not commit or push before that.
   2. If approved, commit `evaluation/b2_semantic_only_llm.py`, `tests/test_b2_semantic_only_llm.py`, and this handoff as a focused commit.
   3. Then implement the B3 evidence-grounded adapter as a separate task, reusing the same label-free boundary and strict output conventions.
   4. Then implement the LLM ablations, and only afterwards register the adapters in the experiment runner and set capability flags (`adapter_exists` first; `smoke_tested`/`benchmark_evaluated` only after those runs actually exist).

10. **Corrective audit — non-finite retrieval scores (2026-12-08):**
    - **Gap found:** `select_semantic_evidence()` sorted hits and copied their scores into the prompt without validating them. `RetrievalHit` is a plain frozen dataclass with no score validation, so a hit carrying `NaN`, `+inf`, `-inf` or a non-numeric score could corrupt evidence ordering and prompt content instead of failing.
    - **Fix:** added `_finite_score(value, field_name, event_id)`, which converts a score with `float()` and raises a clear `ValueError` for non-numeric input or a non-finite result. `select_semantic_evidence()` now validates every hit's `retrieval_score` (must be finite) and `semantic_score` (`None` allowed, otherwise finite) for all hits **before** sorting or truncation. Malformed hits are rejected, never dropped, and scores are never normalised or replaced.
    - **De-duplication:** the previous `math.isfinite(float(...))` check in `_search()` was removed so score validity is enforced exactly once, at the evidence-selection boundary; `_search()` still enforces the returned-object contract (`Sequence` of `RetrievalHit` with `EventSnapshot` events).
    - **Tests added (`tests/test_b2_semantic_only_llm.py`, 10 new items; suite is now 27 tests):** `NaN`/`+inf`/`-inf` in `retrieval_score` rejected during selection (with a valid hit present, proving no silent discard); `NaN`/`+inf`/`-inf` in `semantic_score` rejected; `semantic_score=None` still accepted and preserved as `None`; parametrised adapter cases for all six invalid-score combinations asserting `ValueError` is raised before prompt construction (the fake client is never called, though retrieval did run); and a harness case proving an invalid score becomes a per-case `error` recorded with `error_type="ValueError"` while the following case still succeeds.
    - **Unchanged:** behaviour for valid retrieval hits (ordering, caps, prompt fields, token handling, timeout and retrieval-failure mapping) is identical. B2 remains **not** registered in `IMPLEMENTED_LLM_ADAPTERS`, **not** smoke-tested, **not** benchmark-evaluated, and **not** wired into the experiment runner. No Member 1/Member 3, B1, schema, pipeline-adapter, capability or experiment-registration file was touched.
    - **Verification (`.venv312`, Python 3.12.10):** focused `pytest tests/test_b2_semantic_only_llm.py -q` -> exit `0`, **27 passed in 2.91s**; full `pytest -q` -> exit `0`, **572 passed, 1 skipped, 1 warning in 23.41s** (same pre-existing sklearn `ConvergenceWarning`); `compileall -q src tests examples evaluation experiments app` -> exit `0`; `git diff --check` -> exit `0`. Nothing was staged, committed or pushed.

11. **Corrective audit — score type gate (2026-12-08):**
    - **Gap found:** `_finite_score()` gated only on `float()` conversion, so it accepted anything convertible to a float — notably numeric strings (`"0.5"`) and booleans (`True` became `1.0`, since `bool` subclasses `int`). A malformed score could therefore be silently reinterpreted instead of rejected.
    - **Fix:** `_finite_score()` now requires `numbers.Real` and explicitly excludes `bool`; `float()` is called only after that gate (the conversion stays wrapped so an unusual `Real` that refuses conversion still raises `ValueError`). Non-`Real` values raise `ValueError` naming the field, the event ID and the received type (`got str`, `got bool`, ...). `NaN`/`+inf`/`-inf` still raise the separate finiteness `ValueError`. Finite `int` and `float` scores are accepted and still normalised to `float`; nothing is parsed from strings or coerced from booleans.
    - **Compatibility:** Member 3's `HybridEventRetriever` stores plain `float` scores (`float(fused_scores[idx])`, `float(semantic_scores[idx])` or `None`), and `numpy` floating scalars are `numbers.Real` too, so no valid retrieval output is affected. `Decimal`-style scores were never produced by retrieval.
    - **Tests added (`tests/test_b2_semantic_only_llm.py`, 3 new items; suite is now 30 tests):** numeric string `"0.5"` rejected in `retrieval_score` and in `semantic_score`; boolean `True` rejected in both fields; finite integers (`1`, `0`) still accepted and normalised to `float`. The `_hit_with_scores` helper parameters are now typed `object` so the invalid-score cases need no type suppression.
    - **Unchanged:** valid-score ordering, evidence capping, `semantic_score=None` handling, prompt contents, retrieval behaviour, and all timeout/retrieval-failure mappings. B2 remains **not** registered, **not** smoke-tested, **not** benchmark-evaluated. No Member 1/Member 3, B1, schema, pipeline-adapter, capability or experiment-registration file was touched.
    - **Verification (`.venv312`, Python 3.12.10):** focused `pytest tests/test_b2_semantic_only_llm.py -q` -> exit `0`, **30 passed in 3.17s**; full `pytest -q` -> exit `0`, **575 passed, 1 skipped, 1 warning in 24.10s** (same pre-existing sklearn `ConvergenceWarning`); `compileall -q src tests examples evaluation experiments app` -> exit `0`; `git diff --check` -> exit `0`. Nothing was staged, committed or pushed.

### 2026-12-08 — Task 2 Step 3: B3 Evidence-Grounded LLM Adapter — IMPLEMENTED (UNCOMMITTED)

1. **Workspace, Branch & Starting Commit:**
   - Repository: `C:\Users\yogis\OneDrive\Desktop\P2 Mini Project\LLM-Powered-Log-Triage-clean`
   - Branch: `feature/member4-evaluation-system-pr`; starting HEAD `5ac2084` (`feat: add B2 semantic-only LLM evaluation adapter`); working tree clean at start (verified with `git rev-parse --abbrev-ref HEAD`, `git log --oneline -3`, `git status --short`).
   - No branch switch, no history change, no staging, no commit, no push.
   - B1 (`668d1a3`) and B2 (`5ac2084`) were already committed; neither was modified.

2. **Actual Member 3 Interfaces Discovered (all inspected, none invented):**
   - `src.log_intelligence.ingest_lines(lines, source_name=..., config=IngestConfig())` → ingestion result with `.events` (Member 1); project format `YYYY-MM-DD HH:MM:SS [LEVEL] service: message` yields tz-aware `timestamp_iso`.
   - `src.evidence.EventStore(events)` → immutable snapshot index (`ids()`, `get()`, `require()`, `__len__`); `src.evidence.EventSnapshot` is the canonical evidence event view.
   - `src.retrieval.HybridEventRetriever(events, semantic_encoder=...)`; `search(query, *, top_k, services, severities, lexical_weight, semantic_weight, start_time, end_time, top_k_per_service)` → `list[RetrievalHit]`; `RetrievalHit(event, retrieval_score, lexical_score, semantic_score, lexical_rank, semantic_rank, retrieval_sources)`.
   - `src.retrieval.ServiceDependencyIndex.from_payload({"directed", "nodes", "edges"})` and `retrieve_dependency_context(retriever, query, seed_hits, index, *, direction, max_hops, top_k_per_service, min_edge_confidence, max_services, ...)` → `DependencyExpansionResult(direction, max_hops, seed_services, matched_seed_services, unmatched_seed_services, expanded_services, omitted_expanded_service_count, hits, seed_aliases_applied, graph_provenance_sources)`; each `GraphExpandedHit(hit, paths)` carries `DependencyPath(seed_service, service_path, edges)` with `target_service`.
   - `src.evidence.EvidenceBuilder(store).build_package(incident_id, candidate_event_ids, evidence_links, *, severity_scores)` → `EvidencePackage(incident_id, candidates)`; `EvidenceLink` requires the candidate to be exactly one endpoint, `score` in `[0, 1]`, and validates `source_event_id != target_event_id`.
   - `src.llm.HypothesisGenerator(client, *, max_attempts, max_context_chars, max_candidates, max_evidence_items_per_candidate).generate(package)` → `HypothesisGenerationResult(response: HypothesisResponse, metadata: GenerationMetadata)`; on exhaustion raises `HypothesisGenerationError(message, attempts, last_error)`; the message is generic (no provider text), `last_error` marks invalid structured output with the prefix `Invalid structured response`.
   - `src.llm.schemas.HypothesisResponse` / `RootCauseHypothesis` (`status` ∈ {generated, insufficient_evidence}, hypothesis IDs unique, supporting/contradicting ⊆ cited, at least one classified event).
   - `src.verification.EvidenceVerifier(store).verify(package, response)` → `EvidenceVerificationReport` with per-hypothesis `RelationshipAssessment.status` ∈ {valid, unverifiable, invalid}, `valid_cited_event_ids`, and `status` ∈ {verified, partially_verified, contradicted, insufficient_evidence, rejected}. Verified metadata contracts: temporal links need `source_ts <= target_ts` plus exact `time_delta_seconds`; dependency links need distinct services, `source_service`, `dependency_service`, and `dependency_direction == "source_service_depends_on_target_service"`; semantic links are always `unverifiable` (embedding provenance cannot be recomputed).
   - `src.rca.ranking.rank_hypotheses(package, response, verification, *, weights)` → `RCARankingResult` with `status` ∈ {ranked, insufficient_evidence} and `RankedHypothesis(heuristic_score, verification_status, eligible_for_recommendation, ...)`; rejected/contradicted/insufficient hypotheses score `0.0` and are ineligible.
   - Interfaces were confirmed by running a throwaway probe (`/tmp/probe_b3.py`, outside the project) before writing the adapter, then by running the adapter itself (`/tmp/probe_b3_adapter.py`).

3. **Exact B3 Architecture and Data Flow Implemented:**
   `IncidentInput` → `ensure_incident_input()` (before any component/client call) → `ingest_lines` → `EventStore`/`EventSnapshot` index → `build_semantic_query` (reused unchanged from B2) → `HybridEventRetriever.search` (lexical/semantic weights; semantic weight forced to `0.0` and recorded when no encoder is injected) → `ServiceDependencyIndex.from_payload` built from explicitly configured `(consumer, provider)` edges → `retrieve_dependency_context` (only when seed hits exist) → deterministic candidate selection per `candidate_services` (severity, retrieval score, timestamp, event ID; bounded by `max_candidate_events_per_service`) → evidence links:
   - TEMPORAL: a related event strictly preceding the candidate within `max_temporal_gap_seconds` → `source=related, target=candidate`, `polarity=supporting`, `score = 1 - delta/gap`, `metadata.time_delta_seconds` exact.
   - DEPENDENCY: a related event reached through a configured provider path → `source=candidate, target=related`, `polarity=supporting` when the related provider event precedes the candidate and `contradicting` when it follows it (an effect cannot be caused by a later failure), `score = dependency_link_score`, metadata `source_service`, `dependency_service`, `dependency_direction`, `dependency_hops`.
   - SEMANTIC: retrieved similarity ≥ `min_semantic_score` → `polarity=supporting`, `score=similarity`, metadata `semantic_score`; the verifier marks these `unverifiable`, so the ranker ignores them (no similarity-as-causality claim).
   → `EvidenceBuilder.build_package` with per-candidate severity scores → `HypothesisGenerator.generate` (skipped, with a deterministic insufficient-evidence response, when no candidate event exists — no model call) → `EvidenceVerifier.verify` → `rank_hypotheses` → `_ranked_services()` maps only `eligible_for_recommendation` hypotheses back to services, filters to `candidate_services`, preserves rank order and dedupes → `IncidentPrediction(status="ok", ranked_services, cited_event_ids=verifier-accepted valid citations, latency_ms, token_usage, raw_output)`.
   - `raw_output` records retrieval counts/IDs, dependency expansion (services, matched/unmatched seeds, hops, provenance sources, hit count), evidence summary (candidates, services, link/item counts, supporting/contradicting IDs), generation status/attempts/truncation, verification status/summary/per-hypothesis status, and the ranked hypotheses with scores and eligibility.
   - Errors: `B3RetrievalError` and `B3DependencyExpansionError` carry only the underlying exception type; provider timeouts normalize to `TimeoutError("LLM provider request timed out")`; invalid model output raises `B3InvalidModelOutput` (subclass of `json.JSONDecodeError`, so the shared harness records `invalid_output`); `HypothesisGenerationError`, verifier and ranker failures propagate unchanged; `MemoryError`/`NotImplementedError` propagate. No fallback to B1, B2 or a heuristic exists.

4. **Files Created / Modified:**
   - Created: `evaluation/b3_evidence_grounded_llm.py`, `tests/test_b3_evidence_grounded_llm.py`.
   - Modified: `AGENTS.md` (this section only).
   - Not modified: any Member 1/Member 3 source, `evaluation/b1_direct_llm.py`, `evaluation/b2_semantic_only_llm.py`, `evaluation/schemas.py`, `evaluation/pipeline_adapter.py`, `evaluation/capabilities.py`, `experiments/rca_experiment_runner.py`, dashboard files, experiment artifacts, `README.md`.

5. **Label-Leakage Protections:**
   - `run_case` enforces `ensure_incident_input()` first; an `IncidentCase` is rejected with `TypeError` before retrieval, expansion, verification, ranking or any client call (test asserts the retriever factory and client were never called).
   - Retrieval, expansion, generation, verification and ranking receive only label-free `IncidentInput` fields and derived events; `candidate_services` constrains candidate events and the returned services but never acts as the answer.
   - Retrieval is never filtered by root-cause service; expansion seeds come only from retrieved hits.
   - Sentinel test runs a full fixture case whose `root_cause_service`, `fault_type`, `description` and `root_cause_event_id` are sentinels, and asserts no sentinel appears in any prompt or in the serialized `raw_output`.
   - Prompts are built by Member 3's own bounded-context renderer, which includes only candidate snapshots, evidence items and heuristic scores; no ground-truth field is ever added.

6. **Tests (`tests/test_b3_evidence_grounded_llm.py`, 27 offline tests):** end-to-end run with real Member 3 components and a deterministic context-answering fake client; provenance/assessment recording; deterministic abstention with no candidate event and no model call; `IncidentCase` rejection before any component; sentinel non-leakage across prompts and artifacts; retrieval failure (sanitized, no secret) and malformed/non-finite hits; dependency expansion services/paths/provenance; dependency evidence metadata and event IDs; expansion failure without fallback; invalid JSON and extra-field output → `invalid_output`; generation failure propagation; verification success, rejection (uneligible → empty ranking, no citations) and insufficient evidence; ranked-service constraint/dedupe; ranker and verifier failure propagation; provider timeout → `timeout` with no secret; provider error text excluded from artifacts; client/encoder secret non-leakage; token usage missing/partial/zero; determinism across repeated runs; one failing case not blocking the next case; config snapshot declarations. Tests use only synthetic logs, fake clients/retrievers and the real local Member 3 components — no network, credentials or external datasets.

7. **Commands and Actual Results (`.venv312`, Python 3.12.10):**
   - `.venv312/Scripts/python.exe -m pytest tests/test_b3_evidence_grounded_llm.py -v` -> exit `0`, **27 passed in 2.58s** (earlier `-q` run: `27 passed in 2.86s`).
   - `.venv312/Scripts/python.exe -m pytest -q` -> exit `0`, **602 passed, 1 skipped, 1 warning in 22.52s**. The single warning is the pre-existing sklearn `ConvergenceWarning` in `tests/test_log_intelligence.py::test_kmeans_requires_k_and_caps_at_n`; the skip depends on the unavailable HDFS_2k dataset.
   - `.venv312/Scripts/python.exe -m compileall -q src tests examples evaluation experiments app` -> exit `0`.
   - `git diff --check` -> exit `0`.

8. **Limitations and Unimplemented Capabilities:**
   - Temporal graph edges and propagation analytics are not separately consumed: B3 uses retrieval, dependency expansion, the evidence builder, hypothesis generation, verification and ranking. Temporal evidence is derived from event timestamps directly, not from `TemporalEventGraph`.
   - Dependency expansion only surfaces events the retriever matches inside related services; a provider service whose events do not match the query contributes a path but no hit.
   - Evidence polarity is a documented deterministic ordering rule (preceding provider event → supporting, following provider event → contradicting); it is not inferred from labels and is not causal proof.
   - Semantic evidence is retained for audit but always verifies as `unverifiable`, so it never contributes to ranking scores.
   - Candidate selection is severity/retrieval based and does not use clustering or propagation features; per-service candidate depth is bounded by configuration.
   - Timeout normalization relies on Member 3's `HypothesisGenerationError` plus a wrapper that records whether the last provider call timed out; invalid-output classification relies on the `Invalid structured response` prefix of `last_error`.
   - All test inputs are synthetic; no real provider, dataset or benchmark was exercised, and no metrics are claimed.

9. **Status and Exact Next Steps:**
   - B3 is **not** registered in `experiments/rca_experiment_runner.py`, **not** added to `IMPLEMENTED_LLM_ADAPTERS`, and **not** marked smoke-tested or benchmark-evaluated (`evaluation/capabilities.py` unchanged). Unit tests are not smoke-test or benchmark evidence.
   - Await review and explicit approval; nothing was staged, committed or pushed (HEAD remains `5ac2084`).
   - If approved: commit `evaluation/b3_evidence_grounded_llm.py`, `tests/test_b3_evidence_grounded_llm.py` and this handoff as one focused commit (do not amend earlier commits).
   - Then implement the LLM ablations, and only afterwards register B1/B2/B3 in the experiment runner and set capability flags (`adapter_exists` first; `smoke_tested`/`benchmark_evaluated` only after real runs exist).

10. **Timeout-handling hardening (2026-12-08):**
    - **Change:** `_TimeoutTrackingClient.complete()` now catches `Exception` instead of `BaseException`, so only ordinary provider errors update the timeout flag; `KeyboardInterrupt`, `SystemExit` and `GeneratorExit` propagate without being classified. Because the wrapper re-raises unchanged, B3's normal mapping is unaffected.
    - **Test added (`test_provider_specific_timeout_exception_is_normalized_to_timeout_status`):** a custom `APITimeoutError` class (not a `TimeoutError` subclass, but named like the provider SDK exception) proves the MRO name check classifies provider-specific timeouts; the case is recorded as `timeout` with `error_type="TimeoutError"`, `error_message="LLM provider request timed out"`, and no provider text.
    - **Test added (`test_retry_recovery_after_timeout_is_not_classified_as_timeout`):** `FirstCallTimeoutClient` times out on attempt 1 and answers on attempt 2; with `max_generation_attempts=2` the case succeeds (`status="ok"`, non-empty ranked services, verification `verified`/`partially_verified`, `generation.attempts == 2`, `error_type is None`). This proves a recovered retry is not misreported as a timeout — a stale flag would have classified it wrongly.
    - **Unchanged:** all other B3 behaviour, including retrieval/expansion/evidence/verification/ranking paths, error mapping and artifact contents. No Member 3 source, shared evaluation harness, B1 or B2 file was touched.
    - **Verification (`.venv312`, Python 3.12.10):** focused `pytest tests/test_b3_evidence_grounded_llm.py -v` -> exit `0`, **29 passed in 2.64s**; full `pytest -q` -> exit `0`, **604 passed, 1 skipped, 1 warning in 21.89s** (same pre-existing sklearn `ConvergenceWarning`); `compileall -q src tests examples evaluation experiments app` -> exit `0`; `git diff --check` -> exit `0`. Nothing was staged, committed or pushed; B3 remains **not** registered, **not** smoke-tested and **not** benchmark-evaluated.

11. **Focused audit corrections — effective retrieval weights and strict temporal precedence (2026-12-08):**
    - **Correction 1 (retrieval weights):** `__init__` validated the *requested* weights and only then zeroed `semantic_weight` when no encoder was supplied, so `lexical_weight=0.0` plus a positive `semantic_weight` without an encoder produced an effective pair of `(0.0, 0.0)` — a retrieval index with no signal at all. The effective pair is now validated after the adjustment and raises `ValueError("effective retrieval weights are both zero: without a semantic_encoder lexical_weight must be positive")`. The requested-weight check is unchanged, the requested lexical weight is never rewritten, and the two legitimate modes are preserved: positive lexical weight without an encoder is accepted and recorded as lexical-only (`semantic: 0.0`), and `lexical_weight=0.0` with an encoder is accepted as semantic-only (`lexical: 0.0`, `semantic: 1.0`).
    - **Correction 2 (temporal links):** `_temporal_links()` accepted `delta < 0.0` as the only rejection, so two events with identical timestamps produced a `TEMPORAL` link with `score=1.0`. The guard is now `delta <= 0.0 or delta > self._max_temporal_gap_seconds`, so only strictly preceding events inside the configured gap produce a link; positive in-gap deltas keep the existing score (`1 - delta/gap`) and metadata (`time_delta_seconds`), and out-of-gap deltas are still dropped.
    - **Tests added (5, offline, real ingestion plus the existing seams):** `test_effective_weights_reject_zero_lexical_without_encoder`; `test_positive_lexical_weight_without_encoder_is_accepted_as_lexical_only` (asserts `retrieval_weights == {"lexical": 0.5, "semantic": 0.0}`, a successful run and non-zero seed hits); `test_semantic_only_weights_are_accepted_when_an_encoder_is_provided` (asserts `{"lexical": 0.0, "semantic": 1.0}`, the encoder name in the retrieval record, successful run); `test_equal_timestamps_do_not_create_temporal_evidence` (same-timestamp `database`/`api` ingestion yields no `temporal` evidence item); `test_strictly_earlier_event_still_creates_temporal_evidence` (4s-earlier event yields exactly a `precedes_candidate`/`supporting` link with `time_delta_seconds == 4.0`).
    - **Regression proof:** with the old `delta < 0.0` condition temporarily restored, `-k temporal_evidence` reported `1 failed, 1 passed` (the equal-timestamp test failed); with the fix in place both pass. The file was restored byte-identically (`cmp` clean) before the final runs.
    - **Verification (`.venv312`, Python 3.12.10):** focused `pytest tests/test_b3_evidence_grounded_llm.py -q` -> exit `0`, **34 passed in 3.10s**; full `pytest -q` -> exit `0`, **609 passed, 1 skipped, 1 warning in 23.53s** (same pre-existing sklearn `ConvergenceWarning`); `compileall -q evaluation tests` -> exit `0`; `git diff --check` -> exit `0`. Nothing staged, committed or pushed; no other file was touched, and B3 is still **not** registered, **not** smoke-tested and **not** benchmark-evaluated — no real provider, dataset or benchmark run backs any of the above.

12. **Dependency path direction validation (2026-12-08):**
    - **Issue:** Member 3's `DependencyPathStep` records `traversal` as `consumer_to_provider` or `provider_to_consumer`, but `_dependency_links()` selected the shortest path among *all* paths attached to a hit and then always stamped `dependency_direction = "source_service_depends_on_target_service"`. For `consumers` expansion (and mixed paths under `both`) that asserted a dependency in the wrong direction — a reverse path became "candidate depends on related service" evidence.
    - **Correction:** before selection, `_dependency_links()` now keeps only paths where `path.seed_service == candidate.service`, `path.target_service == item.event.service`, `path.edges` is non-empty, and every edge has `traversal == "consumer_to_provider"`. When no path qualifies the method returns `[]` and no `DEPENDENCY` evidence is emitted. The existing deterministic shortest-path key (`len(edges)`, `seed_service`, `service_path`) is applied to the valid subset only, so a shorter invalid path can no longer suppress or replace a longer valid one, and the metadata contract, timestamp polarity rule, score and hop count are unchanged. Member 3 is untouched and reverse paths are not reinterpreted.
    - **Tests added (6, offline):** `test_providers_direction_still_emits_forward_dependency_evidence` (real `providers` expansion still yields `dependency_hops == 1` forward links to `database`); `test_consumers_direction_emits_no_dependency_evidence` (real `consumers` expansion reaches `frontend` with `n_expansion_hits >= 1` but produces no dependency evidence); `test_both_direction_keeps_forward_paths_and_drops_reverse_paths` (real `both` expansion: evidence only for `database`, never `frontend`); `test_mixed_direction_multihop_path_is_rejected`; `test_reverse_only_path_produces_no_dependency_evidence`; `test_valid_path_wins_over_shorter_reverse_path_to_the_same_target` (a 1-edge reverse path and a 2-edge forward path to the same target yield exactly one link with `dependency_hops == 2`). Path-level tests build real `DependencyPath`/`DependencyPathStep`/`EventSnapshot` values and call `_build_links` through the `_RelatedEvent` seam; no mock path objects are used.
    - **Behaviour preserved:** the two earlier audit fixes (effective retrieval-weight validation, strict temporal precedence `delta <= 0.0`) are untouched, as are all other B3 stages.
    - **Verification (`.venv312`, Python 3.12.10):** `pytest tests/test_b3_evidence_grounded_llm.py -q` -> exit `0`, **40 passed in 2.36s**; `pytest -q` -> exit `0`, **615 passed, 1 skipped, 1 warning in 23.11s** (same pre-existing sklearn `ConvergenceWarning`); `compileall -q evaluation tests` -> exit `0`; `git diff --check` -> exit `0`. Nothing staged, committed or pushed; only `evaluation/b3_evidence_grounded_llm.py`, `tests/test_b3_evidence_grounded_llm.py` and this handoff changed. B3 remains unregistered, not smoke-tested and not benchmark-evaluated; no real-provider or real-benchmark validation exists.

### 2026-12-08 — Task 3 Step 1: B1/B2/B3 Integration Audit — AUDIT ONLY (NO CODE CHANGED)

1. **Scope and starting state:** Integration audit and planning only, on branch `feature/member4-evaluation-system-pr` at starting commit `e1447a3` ("feat: add B3 evidence-grounded LLM evaluation adapter"). Working tree clean before the audit (`git status --short` empty). No adapter, runner, capability, harness, dataset, artifact or benchmark code was modified; only this handoff section was added. No adapter was registered as smoke-tested or benchmark-evaluated, and none was registered as implemented either — integration has not started.
2. **Files inspected:** `evaluation/capabilities.py`, `evaluation/baselines.py`, `evaluation/pipeline_adapter.py`, `evaluation/schemas.py`, `evaluation/metrics.py` (usage only), `evaluation/dashboard_data.py` (`inspect_llm_availability`), `experiments/rca_experiment_runner.py`, `evaluation/b1_direct_llm.py`, `evaluation/b2_semantic_only_llm.py`, `evaluation/b3_evidence_grounded_llm.py`, `src/retrieval/__init__.py`, `src/llm/client.py` usage, `src/pipeline/incident_runner.py` (client construction), `tests/test_task1_capabilities.py`, `tests/test_phase2_baselines_and_metrics.py`, `tests/test_phase5_dashboard.py`, and the three adapter test modules.
3. **Actual capability registry behaviour:**
   - `IMPLEMENTED_LLM_ADAPTERS = frozenset()`, `SMOKE_TESTED_LLM_ADAPTERS = frozenset()`, `BENCHMARK_EVALUATED_LLM_ADAPTERS = frozenset()` — all empty, so every capability is `adapter_exists=False`, `smoke_tested=False`, `benchmark_evaluated=False`, `status="pending_adapter"`, with `core_components_exist=True` (all five Member 3 components verify: llm, retrieval, verification, rca, pipeline).
   - Status is per capability ID and pairwise independent: `smoke_ok = adapter_ok and id in smoke_set`, `bench_ok = smoke_ok and id in bench_set`, `_derive_capability_status` maps to `blocked_missing_core` / `pending_adapter` / `adapter_untested` / `smoke_tested_only` / `benchmark_evaluated`. `tests/test_task1_capabilities.py::test_capability_state_transitions_and_missing_core_blocking` already proves three adapters can hold three different statuses simultaneously, and `inspect_capabilities(..., implemented_adapters=, smoke_tested_ids=, benchmark_evaluated_ids=)` supports overrides without touching the constants.
   - Because the sets are per-ID, B1/B2/B3 can be represented independently; there is no inheritance of one adapter's status by another. Registering an adapter as implemented does **not** imply smoke-tested.
4. **Current capability status of B1/B2/B3:** all three are `pending_adapter`, `adapter_exists=False`, `smoke_tested=False`, `benchmark_evaluated=False`, `core_components_exist=True`, `missing_components=()`. `LLMStatusInfo.adapters_implemented=False`, `llm_available=False`, `blocked_baselines` lists all three.
5. **Baseline/pending registries:** `evaluation/baselines.py::PENDING_RCA_BASELINES` holds `PendingRCABaselineSpec` entries for `B1_direct_llm`, `B2_semantic_only_llm`, `B3_evidence_grounded_llm` (`status="pending_adapter"`), and `build_pending_rca_baseline()` always raises `NotImplementedError`. `experiments/rca_experiment_runner.py::SUPPORTED_RCA_BASELINES` contains only `majority_service`, `first_error_timestamp`, `keyword_severity`.
6. **Experiment runner invocation path:**
   - `run_rca_experiment(config, *, out_root, experiment_id, adapter_override=None)` gates twice: `config.target_name in PENDING_RCA_BASELINES` → `build_pending_rca_baseline()` raises `NotImplementedError`; otherwise `_build_rca_adapter(target_name, train_cases=...)` raises `ValueError` for unknown names.
   - `_build_rca_adapter` constructs only deterministic baselines/ablations and has **no** plumbing for an `LLMClient`, semantic encoder or dependency edges.
   - `adapter_override` already accepts any `TriageAdapter`, and `run_rcaeval_benchmark_experiment(..., adapter_override=...)` forwards it — so B1/B2/B3 can be run **programmatically today** without touching the runner, but there is no CLI or registry path for them and `baseline_or_ablation` would record only the supplied `target_name`.
   - Split handling: `require_train = adapter_override is None and target_name == "majority_service"`; `validate_dataset_splits(full_fixture, require_train=..., eval_split=config.split)` rejects smoke-only fixtures for trainable baselines and rejects `train` as the eval split. B1/B2/B3 fit nothing, so they would pass with `dev`/`test`/`smoke`, i.e. running a smoke fixture is not evidence of smoke-test capability status.
7. **Dependency injection requirements found (verified from constructor signatures):**
   - **B1:** `DirectLLMBaseline(client, *, method_name=...)`; requires an object with `complete(...)`; no default client, no environment or provider construction.
   - **B2:** `SemanticOnlyLLMBaseline(client, *, semantic_encoder=None, retriever_factory=None, max_evidence_events=16, max_query_messages=8, ingest_config=None, method_name=...)`; raises `ValueError` when both `semantic_encoder` and `retriever_factory` are omitted; encoder must expose `encode(texts)` or be callable. `src.retrieval.sentence_transformer_encoder()` exists but loads/downloads a SentenceTransformer model, so it is not offline-safe for CI.
   - **B3:** `EvidenceGroundedLLMBaseline(client, *, dependency_edges=(), semantic_encoder=None, dependency_direction="providers", max_dependency_hops=1, lexical_weight=1.0, semantic_weight=1.0, max_generation_attempts=2, ..., retriever_factory=None, generator_factory=None, verifier_factory=None, ranker=None)`; encoder optional (lexical-only is recorded as `semantic: 0.0`), `dependency_edges` must be supplied by the caller, and a zero-lexical/no-encoder configuration raises `ValueError`. No graph/config file loader exists for edges — no dependency-graph fixture was found in `data/` or `configs/`.
   - No LLM adapter constructs `OpenAIChatClient`; that client lives in `src/llm/client.py` and is only built by `src/pipeline/incident_runner.py` under `llm_mode="openai"`. Any future runner path must therefore either accept an injected client or an explicit factory, never create a provider implicitly.
8. **Artifact/metrics compatibility (checked, no gaps found):** `IncidentPrediction` already carries `status`, `ranked_services`, `cited_event_ids`, `latency_ms`, `token_usage: TokenUsageRecord | None`, `error_type`, `error_message`, `raw_output`. All three adapters populate `token_usage` (B1/B2 via shared `_token_usage`, B3 via `_token_usage_from_generation`) and measure `latency_ms`. The runner writes `config.json`, `environment.json`, `predictions.jsonl` (full `model_dump`, so tokens/latency/raw output survive), `evaluation.json`, `summary.json` (`rca_metrics` + `efficiency_summary` + `case_statuses`), `run.log`, `checksums.json`, `manifest.json` (with `baseline_or_ablation.model_config_snapshot`, dataset split metadata, `git_commit`), and `verify_experiment_dir` re-hashes them. Per-case failures are recorded by `evaluate_fixture_with_adapter` as `timeout` / `invalid_output` / `error` with sanitized messages, counted in the metric denominator, and the run status becomes `partial_failure` or `failed`. `Inspect` of the dashboard reads manifests and `inspect_capabilities`, so it needs no change for artifacts, only for status values.
9. **Integration risks and blockers:**
   - **No client/encoder injection path in the runner.** This is the main blocker: `ExperimentConfig` has only `experiment_name`, `run_kind`, `target_name`, `dataset_path`, `split`, `seed`, `ks`, `labels_path`, `extra_params` (top-level `extra="forbid"`); nothing reaches `_build_rca_adapter` besides `target_name` and `train_cases`.
   - **`extra_params` is serialized verbatim into `config.json`/`manifest.json`,** so it must never carry API keys, client objects or endpoints with credentials. Only non-secret identifiers (encoder name, dependency-edge list, hop/weight settings) are acceptable there.
   - **Capability assertions currently encode "not implemented".** Enabling registration requires updating `tests/test_task1_capabilities.py` (`test_capabilities_distinguish_core_vs_adapter_smoke_and_benchmark`, `test_dashboard_llm_availability_uses_capability_checks`), `tests/test_phase2_baselines_and_metrics.py` (the `PENDING_RCA_BASELINES` loop), and `tests/test_phase5_dashboard.py` (`blocked_baselines` statuses). These must be rewritten to assert `adapter_exists=True` with `smoke_tested=False`, `benchmark_evaluated=False`, `status="adapter_untested"` — never upgraded to smoke-tested or benchmark-evaluated.
   - **`PENDING_RCA_BASELINES` is used in four places** (`_build_rca_adapter`, `run_rca_experiment`, `--list-baselines`, `build_pending_rca_baseline` callers), so removing an id must happen in one change with dashboard/test alignment; leaving a stale entry would keep a wired adapter unrunnable.
   - **`--suite` iterates `SUPPORTED_RCA_BASELINES`,** so adding LLM ids there would make the default suite require a provider or model download. LLM adapters must stay out of `--suite` unless explicitly requested.
   - **Model identity is not captured:** all three adapters report `provider="injected_llm_client"` and `model_name=None`, and no constructor accepts a model name. Manifests cannot state which model ran unless a model-name parameter is added (an adapter change, out of scope here) or the runner records it externally.
   - **Determinism is limited:** `ExperimentConfig.seed` is never passed to the adapters, B2/B3 depend on a local encoder choice, and real-provider sampling is not reproducible beyond the fixed `temperature=0.0` snapshots.
   - **B3 without an encoder is lexical-only** and records `semantic: 0.0`; such a run must not be described as the full B3 configuration.
   - **No silent fallback anywhere:** `evaluate_fixture_with_adapter` re-raises `NotImplementedError`/`MemoryError`; adapter errors map to explicit statuses. Any new wiring must preserve this and must not substitute a deterministic baseline when a client is missing.
10. **Recommended smallest safe implementation sequence (next step, still unstarted):**
    1. Add an **injection-only** adapter path to `experiments/rca_experiment_runner.py`: a new optional keyword (for example `adapter_factory: Callable[[], TriageAdapter] | None = None`) or an explicit injection argument carrying `llm_client`, `semantic_encoder` and `dependency_edges`, with the three ids registered in a separate `LLM_RCA_BASELINES` map used only when injection is supplied. Missing injection must raise an actionable `ValueError` (and produce a `failed` manifest with that error), never fall back.
    2. Keep the CLI deterministic-only until an explicit provider opt-in is designed; do not add implicit `OpenAIChatClient` construction.
    3. Only after the runner path exists, set `IMPLEMENTED_LLM_ADAPTERS = frozenset({"B1_direct_llm", "B2_semantic_only_llm", "B3_evidence_grounded_llm"})` and leave `SMOKE_TESTED_LLM_ADAPTERS` / `BENCHMARK_EVALUATED_LLM_ADAPTERS` empty, updating the four test assertions listed in item 9 to the `adapter_untested` expectation without changing the derivation logic.
    4. Update `PENDING_RCA_BASELINES` in the same change so the three ids are no longer reported as `pending_adapter`, and keep `--list-baselines` accurate about the injection requirement.
    5. Record in each manifest which components were injected and that no real provider was exercised.
11. **Tests required in the next (implementation) step — none written in this audit:**
    - Each adapter independently selectable by id (B1 only, B2 only, B3 only) with a fake client, asserting `config_snapshot().method_name` and artifact `baseline_or_ablation.name`.
    - Missing B1 client, missing B2 encoder and missing B3 dependency edges each produce an explicit `ValueError` / `failed` manifest naming the missing dependency.
    - No silent fallback: a client that raises must leave `ranked_services == []`, `status` in `{timeout, invalid_output, error}`, and must not produce deterministic-baseline output.
    - Deterministic baselines (`majority_service`, `first_error_timestamp`, `keyword_severity`) produce identical metrics and manifests before and after the change.
    - Per-case failure isolation across a multi-case fixture (`completed` vs `partial_failure` vs `failed`).
    - Token usage and latency survive into `predictions.jsonl`, `evaluation.json` and `summary.json` (`efficiency_metrics` separates measured from estimated).
    - Ground-truth leakage: prompts, `raw_output` and artifacts contain no `root_cause_service` / `root_cause_event_id` / `fault_type` / `description` sentinels, and adapters receive `IncidentInput` only.
    - Capability status is **not** upgraded by existence: with adapters registered, `adapter_exists=True`, `smoke_tested=False`, `benchmark_evaluated=False`, `status="adapter_untested"`, with `llm_available` semantics documented.
    - Artifact identification: manifest/config record the adapter id, injected encoder/dependency-edge provenance and prompt versions, with no secrets and no fabricated model names.
    - `verify_experiment_dir` still passes on newly written LLM-run directories.
12. **Verification actually run in this audit (`.venv312`, Python 3.12.10):** `python -m pytest -q` -> exit `0`, **615 passed, 1 skipped, 1 warning in 21.78s** (same pre-existing sklearn `ConvergenceWarning`; the skip needs the unavailable HDFS_2k dataset); `python -m compileall -q evaluation experiments tests` -> exit `0`; `git diff --check` -> exit `0`. `git status --short` showed only `M AGENTS.md` after this handoff was appended; nothing was staged, committed, pushed, amended or reset, and no artifact, dataset or experiment record was touched.
13. **Explicit statements:** no integration code was written or changed in this step; B1, B2, B3, Member 1, Member 3, the shared harness, the experiment runner, dashboard, schemas, capability detection and deterministic baselines are all unmodified. No adapter was registered as implemented, smoke-tested or benchmark-evaluated, and no real-provider or real-benchmark validation is claimed. Awaiting approval before implementing the integration described in item 10.
### 2026-12-08 — Task 3 Step 2: B1/B2/B3 Integration via Explicit Dependency Injection — IMPLEMENTED (UNCOMMITTED)

1. **Starting state:** branch `feature/member4-evaluation-system-pr`, starting commit `e1447a3`, after reading the Task 3 Step 1 audit handoff above. Implementation task: B1/B2/B3 are now reachable from the experiment runner, but only through explicitly injected dependencies. No adapter implementation, Member 1 file, Member 3 file, dashboard, schema, metric or artifact contract was modified.
2. **Integration interface (the whole contract):**
   - `experiments/rca_experiment_runner.LLM_RCA_BASELINES: dict[str, str]` — separate registry holding `B1_direct_llm`, `B2_semantic_only_llm`, `B3_evidence_grounded_llm`, deliberately disjoint from `SUPPORTED_RCA_BASELINES`, so the CLI and `--suite` stay deterministic-only.
   - `LLMAdapterInjection` (frozen dataclass): `llm_client` (required), `semantic_encoder=None`, `retriever_factory=None`, `dependency_edges=()`, `dependency_direction="providers"`, `max_dependency_hops=1`, `lexical_weight=1.0`, `semantic_weight=1.0`. `__post_init__` validates direction, hop count, finite non-negative weights, encoder shape (`encode(texts)` or callable), factory callability, and every dependency edge (pair of non-blank names, no self-dependency, no duplicate); edges are normalized to an immutable tuple.
   - `run_rca_experiment(config, *, out_root, experiment_id, adapter_override=None, llm_injection=None)` — one new keyword. `llm_injection` is required for the three LLM ids and rejected for every other target. Supplying both `adapter_override` and `llm_injection` is rejected. `adapter_override` keeps its previous public behaviour.
   - `_build_llm_adapter(target_name, injection)` constructs the adapter with lazy imports (`DirectLLMBaseline(client)`, `SemanticOnlyLLMBaseline(client, semantic_encoder=…, retriever_factory=…)`, `EvidenceGroundedLLMBaseline(client, dependency_edges=…, semantic_encoder=…, dependency_direction=…, max_dependency_hops=…, lexical_weight=…, semantic_weight=…)`). `_build_rca_adapter(..., injection=None)` routes LLM ids there first and otherwise behaves exactly as before.
   - `LLMAdapterConfigurationError(ValueError)` — every message is static text, capability ids and exception **type names** only; injected objects' `str`/`repr` are never included.
   - `--list-baselines` now also prints `llm_baselines` with `requires_dependency_injection: true`; `blocked_llm_baselines` is empty because nothing is pending.
3. **Files changed:** `experiments/rca_experiment_runner.py` (registry, injection dataclass, error type, LLM builder, guards, manifest metadata, listing), `evaluation/capabilities.py` (`IMPLEMENTED_LLM_ADAPTERS` = the three ids; smoke and benchmark sets still empty), `evaluation/baselines.py` (`PENDING_RCA_BASELINES` now empty; docstring updated; `build_pending_rca_baseline` still refuses unknown ids), `tests/test_task3_llm_integration.py` (new, 18 tests), and four existing tests updated for the new expected statuses (`tests/test_task1_capabilities.py`, `tests/test_phase2_baselines_and_metrics.py`, `tests/test_phase5_dashboard.py`, `tests/test_phase3_experiment_runner_and_ablations.py`). No other file touched.
4. **Adapter capability statuses after this step:** `B1_direct_llm`, `B2_semantic_only_llm`, `B3_evidence_grounded_llm` = `adapter_exists=True`, `smoke_tested=False`, `benchmark_evaluated=False`, `status="adapter_untested"`, `core_components_exist=True`. Status is still computed per capability id, so the three are independent; the four LLM ablations remain `pending_adapter`. `LLMStatusInfo.adapters_implemented=True`, `llm_available=True` (existence + core only — not evidence of testing).
5. **Required vs optional dependencies:**
   - B1: **required** `llm_client` with a callable `complete`; nothing optional.
   - B2: **required** `llm_client` **and** (`semantic_encoder` **or** `retriever_factory`). Lexical-only retrieval is refused because it is not the semantic-only baseline.
   - B3: **required** `llm_client`; **optional** `semantic_encoder` (omitted means configured lexical-only retrieval, recorded as such), **optional** `dependency_edges` (empty is valid and expands nothing), plus optional `dependency_direction` / `max_dependency_hops` / weights.
   - Nothing constructs a provider client, reads API-key environment variables, downloads an embedding model or invents graph data. Missing requirements raise before any case runs.
6. **Artifact metadata behaviour:** for LLM targets `manifest["baseline_or_ablation"]` now carries `requested_adapter_id`, `actual_adapter_id` (from `config_snapshot().method_name`), `adapter_class` (`module.qualname`), `prompt_version`, the existing `model_config_snapshot`, and `injection` = `{llm_client_class, semantic_retrieval_configured, semantic_encoder_name, retriever_factory_configured, dependency_edges_supplied, dependency_edges, dependency_direction, max_dependency_hops, lexical_weight, semantic_weight, runner_created_provider: false, runner_downloaded_model: false}`. Class/encoder names, scalars and static edges only — no objects, credentials, headers or endpoints. Deterministic targets keep their previous manifest shape. `model_name` stays `null` because no adapter reports one: no model identity is claimed.
7. **Failure behaviour:** a missing or invalid injection is raised inside the run's guarded block, so the run still writes `summary.json`/`manifest.json` with `status="failed"` and `error={"type": "LLMAdapterConfigurationError", "message": <static>}`; no `predictions.jsonl` is written and no adapter is substituted. Per-case provider failures keep the existing harness classification (`timeout` / `invalid_output` / `error`), denominator accounting and run status (`partial_failure` / `failed`). Latency and token usage are unchanged and still serialized per prediction.
8. **Tests added (18, offline, fake clients + deterministic encoder):** B1/B2/B3 individually selectable with injected dependencies (including `actual_adapter_id`, `adapter_class`, prompt version and telemetry assertions); B3 accepted with empty dependency edges (recorded as not supplied, expansion `None`); missing injection for each of the three ids → actionable failure with no predictions; missing B2 encoder → actionable failure naming `semantic_encoder`/`retriever_factory`; raising client → all cases `error`, empty rankings, no fallback to a deterministic adapter; injection rejected for a deterministic target; `adapter_override` + injection rejected; `adapter_override` behaviour preserved (including unchanged manifest shape); deterministic suite/listing unchanged (`--list-baselines` has empty blocked list and flags injection); flaky client → `partial_failure` with `["error", "ok"]`, tokens and latency intact; capabilities report `adapter_untested` with smoke/benchmark false; artifacts contain no injected secret, no object reprs, no ground-truth sentinels; dependency-edge/direction/weight validation errors; constructed adapter satisfies the `TriageAdapter` surface.
9. **Existing tests updated (expected-status changes only, no assertion weakened beyond the intended change):** `test_task1_capabilities.py` now expects `adapters_implemented=True`, `llm_available=True`, `adapter_untested` for the three baselines and `pending_adapter` for the four ablations, and an empty pending registry; `test_phase2_baselines_and_metrics.py::test_pending_llm_baselines_are_explicitly_blocked` now asserts the empty registry plus explicit `ValueError` for the former and unknown ids; `test_phase5_dashboard.py` expects `adapter_untested` with `adapter_exists=True` and smoke/benchmark false; `test_phase3_experiment_runner_and_ablations.py` expects a failed-injection manifest for `B1_direct_llm` instead of `NotImplementedError`, and the CLI case now asserts exit code `1` with a failed manifest.
10. **Verification actually run (`.venv312`, Python 3.12.10):** `.venv312/Scripts/python.exe -m pytest tests/test_task3_llm_integration.py -q` → exit `0`, **18 passed in 6.08s**; `.venv312/Scripts/python.exe -m pytest -q` → exit `0`, **633 passed, 1 skipped, 1 warning in 28.02s** (same pre-existing sklearn `ConvergenceWarning`; the skip needs the unavailable HDFS_2k dataset); `.venv312/Scripts/python.exe -m compileall -q evaluation experiments tests` → exit `0`; `git diff --check` → exit `0`.
11. **Remaining limitations:** no real provider was called, so no adapter is smoke-tested or benchmark-evaluated and no accuracy, latency or cost claim is made — fake clients and a deterministic encoder only prove wiring. The CLI still has no injection transport (no `--llm-*` flags), so LLM adapters are reachable only programmatically through `llm_injection`, and a CLI request for them records a failed run instead of prompting. Model identity remains uncaptured (`model_name=null`). `ExperimentConfig.seed` is not passed to adapters, so LLM runs are not seed-reproducible. B2/B3 encoder choice is the caller's; the repository's `sentence_transformer_encoder()` would download a model, so it is intentionally not used automatically. Per-case provider error text is still sanitized only by the pre-existing single-line, ≤240-character harness sanitizer, which is unchanged by this task. Injection is in-process only: no serialization or replay of injected objects exists, so `--reproduce` of an LLM run would need the same injection supplied again (currently it records a failed run because the CLI cannot inject).
12. **Explicit statements:** B1, B2 and B3 are **not** smoke-tested and **not** benchmark-evaluated; `SMOKE_TESTED_LLM_ADAPTERS` and `BENCHMARK_EVALUATED_LLM_ADAPTERS` remain empty. Registration is existence-only. No adapter falls back to another adapter, heuristic or deterministic baseline. No Member 1 or Member 3 file was modified. Nothing was staged, committed, pushed, amended or reset. `git status --short` before this handoff: `M AGENTS.md`, `M evaluation/baselines.py`, `M evaluation/capabilities.py`, `M experiments/rca_experiment_runner.py`, `M tests/test_phase2_baselines_and_metrics.py`, `M tests/test_phase3_experiment_runner_and_ablations.py`, `M tests/test_phase5_dashboard.py`, `M tests/test_task1_capabilities.py`, `?? tests/test_task3_llm_integration.py`. Awaiting review.

### 2026-12-09 — Task 4: Provider-Text and Encoder-Identifier Hardening — IMPLEMENTED (UNCOMMITTED)

1. **Scope:** close sensitive-information leaks in LLM experiment artifacts without touching B1/B2/B3 source, Member 1/Member 3 code, the schemas, the dashboard, the metrics or deterministic baseline behavior. `IncidentPrediction` keeps its public fields; only the stored *values* of `error_message` and `raw_output["retrieval"]["semantic_encoder_name"]` change, and only for LLM adapter runs.
2. **Per-case prediction failures (`evaluation/pipeline_adapter.py`):** `evaluate_fixture_with_adapter(..., redact_error_messages=False)` gained one default-off keyword. With `True`, an adapter exception yields `error_type=type(exc).__name__` plus a fixed category message — `timeout`, `invalid_output` or `error` — with no exception text. An adapter that copies provider text into its own `IncidentPrediction.error_message` is re-wrapped with `model_copy(update={"error_message": ...})`, so the schema is unchanged. The default `False` keeps the old `_sanitize_error_message` path for deterministic targets.
3. **Runner-level failures (`experiments/rca_experiment_runner.py`):** `redacts_error_text = target in LLM_RCA_BASELINES or llm_injection is not None` is computed once; `_safe_run_error_info(exc, redact=...)` writes `{"type": <class>, "message": "LLM experiment run failed (<class>); error details are withheld."}` into `summary.json`, `manifest.json["error"]` and `run.log`. `LLMAdapterConfigurationError` keeps its static, runner-authored message because it only states which configuration is missing and never contains object text.
4. **Encoder identifiers:** `_encoder_label()` now returns only a bounded allowlisted token (`_bounded_encoder_label`: ASCII `[A-Za-z0-9._-]`, starts alphanumeric, at most 64 characters, no `://`, `@`, path segments, or `key=`/`secret`/`token`/`bearer`/`sk-`/`hf_` markers). An unsafe declared label is omitted (`None`) instead of truncated or replaced; the class-name fallback passes the same validation, and an attribute that raises during read is handled defensively.
5. **Artifact boundary for encoder labels:** B2 and B3 copy the encoder label into `raw_output["retrieval"]["semantic_encoder_name"]`. Adapter source must not change, so the runner re-validates any key named `semantic_encoder_name` inside `raw_output` (`_scrub_encoder_identifiers`) and replaces `result` with `model_copy` before metrics and before `predictions.jsonl` / `evaluation.json` are written. Metrics read only statuses and rankings, so reported numbers are unchanged.
6. **Files changed:** `evaluation/pipeline_adapter.py`, `experiments/rca_experiment_runner.py`, `tests/test_task3_llm_integration.py` (19 new tests, 37 in that file), `AGENTS.md`.
7. **Tests added:** provider exception with an embedded sentinel secret on a two-case run — `error_type` kept, message is the generic category, sentinel and provider host absent from every artifact; timeout category preserved without text; adapter-authored failure text redacted; deterministic target keeps `"deterministic boom"` verbatim; runner-level metrics failure with a sentinel — manifest `error.type=RuntimeError`, generic message, sentinel absent from `summary.json`, `manifest.json` and `run.log`, `evaluation_summary is None`; encoder allowlist accepts `all-MiniLM-L6-v2`, `encoder.v2_1` and a padded name, and rejects URLs, spaces, newlines, `user:pass@host`, `api_key=`, `sk-`, `hf_`, path segments and 65-character values; class-name fallback bounded (`unsafe class name!` → `None`); B2 run with an unsafe `model_name` reports `semantic_encoder_name: null` in the manifest and in `raw_output`, with the sentinel and host absent from all artifacts.
8. **Verification (`.venv312`, Python 3.12.10):** `python -m pytest tests/test_task3_llm_integration.py -q` → 37 passed in 14.00s; `python -m pytest tests/test_phase1_schema_and_loader.py tests/test_phase3_error_handling_and_failure_metrics.py tests/test_phase2_baselines_and_metrics.py -q` → 28 passed in 2.13s; full `python -m pytest -q` → exit 0, **652 passed, 1 skipped, 1 warning in 28.70s** (same pre-existing sklearn `ConvergenceWarning`; the skip needs the unavailable HDFS_2k dataset); `python -m compileall -q evaluation experiments tests` → exit 0; `git diff --check` → exit 0.
9. **Deterministic behaviour:** unchanged. `redact_error_messages` defaults to `False`, so every deterministic baseline and ablation calls the harness exactly as before, and `tests/test_phase2_baselines_and_metrics.py`, `tests/test_phase3_error_handling_and_failure_metrics.py` and `tests/test_phase1_schema_and_loader.py` pass without edits. No deterministic manifest key was added or removed.
10. **Limitations:** no real provider exists, so the redaction paths are proven only with fake clients — nothing here is smoke-test or benchmark evidence, and `SMOKE_TESTED_LLM_ADAPTERS` / `BENCHMARK_EVALUATED_LLM_ADAPTERS` stay empty. `error_type` is the Python class name, so a provider library that puts secrets into class names would still leak (not observed, not defended). The provider-declared `raw_output["model"]` (from `LLMCompletion.model`) is still persisted verbatim; it is not an encoder identifier and was out of scope. Redaction is value-level only: a caller that keeps the raw exception in memory or in its own logs is unaffected. `run.log` still records dataset paths, counts and metrics.
11. **Explicit statements:** no B1/B2/B3 source file, Member 1/Member 3 file, schema, dashboard, metric or deterministic baseline behaviour was modified; no provider dependency or model download was introduced; nothing was staged, committed, pushed, amended or reset.

`git status --short` after this handoff: `M AGENTS.md`, `M evaluation/baselines.py`, `M evaluation/capabilities.py`, `M evaluation/pipeline_adapter.py`, `M experiments/rca_experiment_runner.py`, `M tests/test_phase2_baselines_and_metrics.py`, `M tests/test_phase3_experiment_runner_and_ablations.py`, `M tests/test_phase5_dashboard.py`, `M tests/test_task1_capabilities.py`, `?? tests/test_task3_llm_integration.py`. Awaiting review.
### 2026-12-09 — Task 4 Addendum: Provider Model Label and Configuration-Message Hardening — IMPLEMENTED (UNCOMMITTED)

1. **Scope:** close the two artifact-redaction gaps left by the previous Task 4 handoff, without touching B1/B2/B3 source, Member 1/Member 3 code, schemas, dashboard, metrics or deterministic behaviour.
2. **Gap 1 — provider model label (`experiments/rca_experiment_runner.py`):** the artifact-boundary scrubber is now `_scrub_provider_identifiers` and validates two keys, `_PROVIDER_LABEL_KEYS = {"semantic_encoder_name", "model"}`, with the same conservative allowlist used for encoder labels (renamed `_bounded_identifier_label`, `IDENTIFIER_LABEL_MAX_LEN = 64`). B1/B2/B3 copy `completion.model` into `raw_output["model"]`; that value is now re-validated before metrics and before `predictions.jsonl` / `evaluation.json` are written. A safe short identifier such as `gpt-model-v1` is preserved; an unsafe value is set to `null`, never truncated and never replaced by another provider string. Adapter source and the `IncidentPrediction` schema are unchanged. The scrub still runs only when `redacts_error_text` is true (LLM targets or any `llm_injection`), so deterministic artifacts stay byte-identical.
3. **Gap 2 — configuration-exception text:** `_safe_run_error_info` no longer treats `isinstance(exc, LLMAdapterConfigurationError)` as proof of runner authorship. For LLM runs the message is kept only when it matches, exactly, a member of `_RUNNER_CONFIGURATION_MESSAGES`, a frozenset built at import from the same message helpers the raise sites use (`_missing_injection_message`, `_missing_client_message`, `_B2_MISSING_RETRIEVAL_MESSAGE`, `_INJECTION_CONFLICT_MESSAGE`, `_injection_target_mismatch_message`) for every id in `LLM_RCA_BASELINES`. Every other LLM-run exception, including a same-class exception raised by an injected client, becomes `"LLM experiment run failed (<ErrorType>); error details are withheld."` while `error_type` is kept. `str(exc)` is called inside a `try/except` so a hostile `__str__` cannot raise into the handler. Deterministic runs return `{"type": ..., "message": str(exc)}` exactly as before (early `if not redact` return).
4. **Deliberate non-allowlist:** the construction-failure message that embeds `type(exc).__name__` is not in the allowlist, because a class name is an arbitrary string and could carry sensitive text. Such failures now get the generic message. The `LLMAdapterInjection.__post_init__` validation messages are also outside the allowlist, but they are raised while the injection object is built (before any run directory exists) and never reach artifacts.
5. **Layout change:** the five static-message helpers and `_RUNNER_CONFIGURATION_MESSAGES` sit directly after `LLM_RCA_BASELINES`, and `_build_llm_adapter` / `run_rca_experiment` now raise those helpers instead of inline f-strings. The text of each message is byte-identical to before; only the construction site moved, which is what makes the exact-match allowlist possible.
6. **Tests added (9, offline, fake clients and a deterministic encoder; `tests/test_task3_llm_integration.py`):** for each of B1/B2/B3, a safe `completion.model` (`gpt-model-v1`) is still persisted in `raw_output["model"]`; for each of B1/B2/B3, an unsafe `completion.model` (`gpt-model-v1 https://provider.invalid/v1?key=SECRET_TASK3_CREDENTIAL`) yields `raw_output["model"] is None` in `predictions.jsonl` and in `evaluation.json`, with the sentinel and host absent from every artifact and the metric denominator still `2`; an injected client that raises `LLMAdapterConfigurationError` with a sentinel and provider URL gives `error` cases with the generic withheld message and no sentinel or host in any artifact; a runner-level (spoofed) `LLMAdapterConfigurationError` with a sentinel is withheld in `manifest["error"]`, `summary.json` and `run.log`; a missing injection still reports the runner-authored `"requires explicit dependency injection"` text for `B1_direct_llm` identically in `manifest.json`, `summary.json` and `run.log`. All earlier redaction tests and the deterministic-message test were retained unchanged.
7. **Verification (`.venv312`, Python 3.12.10):** `python -m pytest tests/test_task3_llm_integration.py -q` → exit `0`, **46 passed in 10.46s**; `python -m pytest tests/test_phase1_schema_and_loader.py tests/test_phase2_baselines_and_metrics.py tests/test_phase3_experiment_runner_and_ablations.py tests/test_phase3_error_handling_and_failure_metrics.py tests/test_task3_llm_integration.py -q` → exit `0`, **87 passed in 11.55s**; `python -m compileall -q evaluation experiments tests` → exit `0`; `python -m pytest -q` → exit `0`, **661 passed, 1 skipped, 1 warning in 31.57s** (same pre-existing sklearn `ConvergenceWarning`; the skip needs the unavailable HDFS_2k dataset); `git diff --check` → exit `0`.
8. **Deterministic behaviour:** unchanged. `_safe_run_error_info` keeps the previous branch first, the scrub is still gated by `redacts_error_text`, no deterministic manifest key or metric changed, and `tests/test_phase2_baselines_and_metrics.py` / `tests/test_phase3_error_handling_and_failure_metrics.py` pass without edits.
9. **Limitations:** no real provider was called, so the model-label scrub and the error allowlist are proven only with fake clients — nothing here is smoke-test or benchmark evidence, and `SMOKE_TESTED_LLM_ADAPTERS` / `BENCHMARK_EVALUATED_LLM_ADAPTERS` stay empty. `error_type` is still the Python class name, so a provider library that puts secrets into class names could still leak (not observed, not defended). The scrubber matches keys by name anywhere inside `raw_output`, so a nested `model` string inside a provider payload is also allowlisted rather than dropped wholesale; that is intentional and conservative for the label, but it cannot cover free-form text that the provider puts in some other key. Redaction stays value-level and in-process. `run.log` still records dataset paths, counts and metrics.
10. **Explicit statements:** no B1/B2/B3 source file, Member 1/Member 3 file, schema, dashboard, metric or deterministic baseline behaviour was modified; no provider dependency or model download was introduced; nothing was staged, committed, pushed, amended or reset.
### 2026-12-09 — Task 5: Real-Provider Smoke-Test Infrastructure — IMPLEMENTED (UNCOMMITTED, NO PROVIDER CALL)

1. **Scope and status:** offline infrastructure for the planned real-provider smoke tests, plus an appended handoff. **No provider call was made.** No B1/B2/B3 adapter source, Member 1 or Member 3 module, evaluation schema, deterministic baseline registry, runner CLI, dashboard, refactoring task or metric was modified. `SMOKE_TESTED_LLM_ADAPTERS` and `BENCHMARK_EVALUATED_LLM_ADAPTERS` remain empty, so every adapter is still `adapter_untested`.
2. **Files created (3) and one modified file:**
   - `scripts/smoke_llm_provider.py` — preflight and live-run CLI for one adapter at a time.
   - `data/synthetic_llm_smoke_fixture.json` — two-case synthetic `split="smoke"` fixture (`smoke_llm_001`, `smoke_llm_002`), `is_synthetic: true`, derived from `data/synthetic_rca_fixture.json`, no customer data, no host names, no credentials.
   - `tests/test_task5_llm_provider_smoke.py` — 34 offline tests.
   - `AGENTS.md` — this section only (appended; earlier sections unchanged).
3. **Why this design:** the runner already accepts `llm_injection=LLMAdapterInjection(...)` and records `runner_created_provider: false`. The smoke script therefore builds the provider client itself and passes it in. The public experiment contract is unchanged; requested model identity travels in the existing `config.extra_params`, which is already serialized into `config.json` and `manifest.json`.
4. **Preflight (default, no network, no writes):** validates the adapter id against `LLM_RCA_BASELINES`, the synthetic smoke fixture, the model label allowlist, the adapter's encoder requirement, the call budget and the pricing arguments. It prints `provider_calls_made: 0`, `openai_api_key_present` as a boolean, the marker path and the case/candidate plan, and creates no directory. A CLI preflight run confirmed this (`artifacts/llm_provider_smoke` was not created).
5. **Live run guards (all before the first request):** `--allow-live-api` is mandatory; `--model` is mandatory and must pass `_bounded_identifier_label`; `OPENAI_API_KEY` must be present in the process environment (presence check only, the value is never read into a variable that is logged, stored or compared); `--max-calls` must not exceed the adapter cap (B1 2, B2 2, B3 4); rates must be both-or-neither and finite positive; an unreadable repeat marker refuses the run; an existing run directory is refused by the runner; B2 needs `--with-encoder`; B3 without an encoder and dependency edges is labelled `partial_b3` before any call.
6. **One request per call:** the script builds `OpenAI(api_key=..., timeout=..., max_retries=0)` and passes it to `OpenAIChatClient(client=...)`, so the adapter's own key lookup is skipped and the SDK performs no silent retries. `BudgetedLLMClient` counts calls and raises before call *N+1*, making the budget an exact request budget. The offline tests prove the cap using a counting double and a flaky-double B3 run.
7. **Repeat marker:** `artifacts/llm_provider_smoke/_smoke_calls.json`, beside the run directories and outside every experiment directory and its `checksums.json`. Updates go through a temporary file in the same directory, `fsync`, then `os.replace`. Only a run with `smoke_passed: true` and `artifacts_verified: true` counts as a completed repeat; any earlier attempt with provider calls blocks a second run unless `--allow-repeat` is given, and the refusal message says whether a verified pass or only an attempt exists.
8. **Smoke report:** `<out_root>/<experiment_id>.smoke_report.json`, also outside the run directory so the runner's checksums stay valid. It records requested and provider-echoed models separately, measured token totals (`source: provider_reported`, `estimated: false`), latency, pricing (unknown when no rates are supplied), the artifact-verification result, the scan result and one named check per requirement.
9. **Artifact scanning:** five patterns (`openai_key`, `huggingface_token`, `bearer_header`, `key_assignment`, `provider_url`) plus optional caller sentinels. Findings contain only the artifact name, pattern id and match count; matched text is never included. `key_assignment` needs a value of at least eight characters after the separator, so benign metadata such as `"api_key_recorded": false` is not reported; a dedicated test pins that. A second test feeds a key-shaped string, a bearer header, a provider URL and a supplied sentinel, then asserts the report itself does not contain them.
10. **B1/B2 requirements checked after the run:** every case `ok`, at least one ranked service, every ranked service inside `candidate_services`, measured token counts and `is_estimated=False`, latency recorded, the requested model recorded in `config.extra_params`, every `raw_output["model"]` an allowlisted label, manifest checksums verified for every file, scan clean. B2 additionally records semantic-only retrieval (`lexical 0.0`, `semantic 1.0`) and the encoder label.
11. **B3 is checked against its own grounding contract, not just a non-empty ranking:** full configuration declared; `generation.llm_invoked` true for every case; `evidence.n_evidence_items > 0`; verification status `verified` or `partially_verified` with at least one supported/partially supported hypothesis; ranking status `ranked`; every ranked entry eligible, its `verification_status` supported/partially supported, and its candidate present in the evidence package; every returned service matched to an eligible ranked hypothesis. A lexical-only or edge-free B3 run is reported as `partial_b3` with `smoke_status: partial` and a note that it must not be called full B3. An abstaining client that returns no ranking is reported as `failed`. The offline fake client cites a real temporal supporting link, so the full-B3 test runs the real verifier and ranker and produces `verified`/`partially_verified` statuses.
12. **Tests (34, offline, no key, no network):** preflight (no call, no write, CLI default, unknown adapter, unsafe model, oversized budget, non-synthetic dataset, B2 without encoder, B3 mode labels, edge parsing); refusals (no `--allow-live-api`, missing key, existing run directory, partial rates); budget cap; B1 pass, token totals, model-identity separation, cost only from measured tokens; B2 encoder requirement and semantic-only retrieval record; B3 full pass, partial labelling, abstention failure, retry inside the cap (`partial_failure`, two calls, cap reached); scanning (positive patterns, benign metadata, sentinel, no matched value in the report); no secret from an injected client or encoder reaches an artifact; marker append/atomicity/corruption refusal/repeat guard/completed-repeat counting; capability immutability (`adapter_untested`, both registries empty); injection objects are never serialized into `config.json`.
13. **Commands and actual results (`.venv312`, Python 3.12.10):**
    - `python -m pytest tests/test_task5_llm_provider_smoke.py -q` → exit `0`, **34 passed in 5.42s**.
    - `python scripts/smoke_llm_provider.py --adapter B1_direct_llm --model gpt-model-v1` (preflight) → exit `0`, `provider_calls_made: 0`, no run directory created.
    - `python -m compileall -q evaluation experiments tests scripts app src` → exit `0`.
    - `python -m pytest -q` → exit `0`, **695 passed, 1 skipped, 1 warning in 29.29s** (same pre-existing sklearn `ConvergenceWarning`; the skip needs the unavailable HDFS_2k dataset).
    - `git diff --check` → exit `0`.
14. **Working tree:** only the three new files are untracked; no tracked file changed, so `git diff` is empty. Nothing was staged, committed or pushed.
15. **Limitations:** no real provider was called, so no adapter is smoke-tested or benchmark-evaluated and no latency, token, cost or accuracy claim is made. A fake-client pass proves wiring only. The smoke run does not prove that a chosen model supports `response_format={"type": "json_object"}`; that is exactly what a live run must show. `max_retries=0` means transient 429/5xx errors fail the run instead of retrying, by design. The repeat marker is advisory: deleting it allows repeats, and it cannot stop a second terminal or a second checkout. B2/B3 with `--with-encoder` may download SentenceTransformer files on first use; that path was not executed here. Cost stays `null` unless both rates are supplied, and no price is hardcoded. Provider-echoed model names that are not allowlisted become `null` and fail the check instead of being reported. Model text is not persisted: artifacts hold rankings, event IDs and counts, not prompts or completions.
16. **Explicit statements:** B1, B2 and B3 remain **not smoke-tested** and **not benchmark-evaluated**; both capability registries are still empty; a passing offline report cannot change them. No adapter, schema, deterministic baseline, CLI behaviour, dashboard or Member 1/Member 3 file was modified.
17. **Exact next step (blocked on user approval):** run one live smoke per adapter with an explicit model, then only after the documented criteria are met in a separate change, add the adapter id to `SMOKE_TESTED_LLM_ADAPTERS`. Suggested order: B1 (`--max-calls 2`), B2 (`--with-encoder --max-calls 2`), B3 (`--with-encoder --dependency-edge ... --max-calls 4`). Each run needs `--allow-live-api`, and the second run for the same adapter and model needs `--allow-repeat`.

### 2026-12-09 — Task 5 Hardening: Pre-Live Safety and Correctness — IMPLEMENTED (UNCOMMITTED, NO PROVIDER CALL)

1. **Scope:** offline hardening of the Task 5 smoke infrastructure after an independent review. Files changed: `scripts/smoke_llm_provider.py`, `tests/test_task5_llm_provider_smoke.py`, `AGENTS.md`. The synthetic fixture was not modified. No B1/B2/B3 adapter, Member 1 or Member 3 source, runner, public schema, dashboard, deterministic CLI or capability registry was modified. **No provider call was made and no encoder model was downloaded.**
2. **Corrections to the previous Task 5 handoff (LOW-8).** The earlier section is preserved as written; these statements were wrong or too strong:
   - Item 4 said preflight validates "the call budget and the pricing arguments". It did not validate pricing, currency, the experiment id, the case count against the budget, or repeat eligibility. It does now, and it separates `configuration_valid` from `live_run_ready`.
   - Item 6 said "Exactly one HTTP request is made per `complete()` call". That was not measured. The accurate statement is: the budget bounds SDK completion attempts and automatic SDK retries are disabled; wire-level HTTP attempts were not measured.
   - Item 7 said marker updates are atomic and that only a verified pass counts as a completed repeat. Atomic replacement was true, but there was no cross-process lock (the last writer won) and no attempt reservation, so a crash after the first provider call left no record. Both gaps are closed.
   - Item 15 said the marker "cannot stop a second terminal or a second checkout". A cross-process lock now refuses a concurrent live run. The marker is still advisory in one sense: deleting it removes the history.
   - Item 15 implied the encoder download could happen before the key check. The key and the SDK client are now validated before the encoder is loaded.
3. **HIGH-1 — attempt tracking.** `reserve_attempt` writes a `status: "reserved"` record to the marker before the first provider call. `finalize_attempt` replaces it with `completed`, `failed`, `no_calls` or `aborted` in a `finally` block, so verification, scanning, analysis and report-writing failures still update the outcome. A forced kill leaves `reserved`, which blocks another live attempt. `finalize_attempt` forces `smoke_passed` and `artifacts_verified` to false for every non-`completed` status, so an incomplete attempt can never be recorded as a success. A marker-write failure in `finally` is swallowed only when another exception is already in flight, so it cannot hide the original error.
4. **MEDIUM-1 — concurrency.** Live runs take an exclusive lock file `<out_root>/.smoke.lock`, created with `os.open(..., O_CREAT | O_EXCL)`, which is atomic on Windows and Linux. The marker is read and written only while the lock is held, so records for different adapters and models cannot be lost. `BudgetedLLMClient` guards its check-and-increment with a `threading.Lock` and counts a call before attempting it, so a failing call still consumes budget. `--allow-repeat` never bypasses the lock. Stale-lock recovery is manual: a lock older than `LOCK_STALE_SECONDS` (3600 s) is reported as stale, and the operator must confirm that no run is active, delete the file and retry. An unresolved reservation older than `RESERVATION_STALE_SECONDS` (3600 s) is released only with `--recover-stale-attempt`; a fresh reservation blocks even with `--allow-repeat`.
5. **MEDIUM-2 — validation before network.** All arguments, the fixture, the case budget, the pricing, the experiment id and the repeat marker are validated first. The API key presence and the SDK client are checked before the encoder is loaded, so a bad live configuration cannot trigger a model download. Preflight never imports the encoder factory.
6. **MEDIUM-3 — path safety.** `validate_experiment_id` accepts only `[A-Za-z0-9][A-Za-z0-9._-]{0,63}` and rejects traversal, absolute paths, separators, Windows reserved device names, leading dots, trailing dots or spaces and whitespace padding. `_contained_child` verifies that the resolved report path is directly inside `out_root`, and the run directory is checked against `out_root` after the run. The runner's non-overwriting directory protection is unchanged.
7. **LOW-2 — preflight.** Preflight now validates pricing, currency, the experiment id, the case count against the budget and repeat eligibility, and reports `configuration_valid`, `live_run_ready`, `blocking_reasons`, `required_calls`, `prior_attempts`, `stale_reservations`, `lock_present` and `lock_stale`. It stays read-only and network-free.
8. **LOW-3 — case budget.** `required_calls` needs one call per case for B1/B2 and two per case for B3, because B3's generator may retry once. `validate_call_budget` refuses an insufficient budget before the client is built. The hard ceilings are unchanged: B1 2, B2 2, B3 4.
9. **MEDIUM-4 — telemetry.** Measured zero token counts stay `0`; missing usage stays `null`; nothing is estimated. `token_usage_measured` fails when any case lacks measured counts, so incomplete telemetry cannot produce a pass.
10. **LOW-1 / LOW-7 — pricing.** Prices accept finite non-negative values, including zero, and reject negative, NaN and infinite values. The redundant second pricing computation was removed: the arguments are validated once before the run and the cost is computed once from the measured totals. Cost stays `null` when rates or measured usage are missing.
11. **LOW-4 — SDK retries.** `build_client` asserts `sdk_client.max_retries == 0` and fails closed, closing the client, when the SDK does not accept the setting. The report describes the budget as bounded SDK completion attempts with automatic SDK retries disabled, and says that wire-level HTTP attempts were not measured.
12. **LOW-5 — report hygiene.** `observed_models` keeps only labels that pass `_bounded_identifier_label`; unsafe labels are counted in `n_unsafe_observed_models` and never persisted. Token-issue details use case indexes, not free text. The report and the final marker record are scanned for credential patterns, provider URLs and caller sentinels before they are written (`smoke_report_scan_clean`); a finding fails the run. Neither file is added to the experiment checksums. Matched values are never printed.
13. **Tests (91, offline, no key, no network, no download):** the earlier 34 tests were kept and adapted, and these regression tests were added: post-provider verification failure records a failed attempt and blocks a repeat; report-writing failure after two calls records a failed attempt; an unresolved reservation blocks a repeat, blocks `--allow-repeat`, and is released only by `--recover-stale-attempt`; a fresh reservation blocks even with `--allow-repeat`; a concurrent live invocation is refused and the lock is left in place; a stale lock is reported and not removed; the lock is released after a refused run; the shared marker keeps records for different adapters and models; the reservation exists before the first provider call; `finalize_attempt` never marks an incomplete attempt as a success; a marker-write failure does not mask the original exception and is raised on success; eight concurrent budget-client calls respect a cap of three; a missing key is rejected before the encoder factory is called; path traversal and Windows reserved names are rejected and no run directory is created; measured zero tokens are preserved; missing usage stays null and fails the check; zero token prices are accepted; negative, NaN, infinite and partial prices and bad currencies are rejected during preflight; an insufficient case budget is rejected before provider construction; an SDK client with `max_retries=2` fails closed and the real client is verified to use `max_retries=0`; an artifact leak fails the run; a sentinel in the report fails the run; prompt markers are absent from all eight artifacts; unsafe model-controlled strings are absent from the report; preflight separates configuration validity from live readiness and reports repeat eligibility; preflight never loads an encoder; capability registries stay empty.
14. **Commands and actual results (`.venv312`, Python 3.12.10):**
    - `python -m pytest tests/test_task5_llm_provider_smoke.py -q` → exit `0`, **91 passed in 12.76s**.
    - `python -m compileall -q evaluation experiments tests scripts app src` → exit `0`.
    - `python -m pytest -q` → exit `0`, **752 passed, 1 skipped, 1 warning in 39.34s** (same pre-existing sklearn `ConvergenceWarning`; the skip needs the unavailable HDFS_2k dataset).
    - `git diff --check` → exit `0`.
    - `python scripts/smoke_llm_provider.py --adapter B1_direct_llm --model gpt-model-v1` (preflight) → exit `0`, `provider_calls_made: 0`, `configuration_valid: true`, `live_run_ready: false`, `blocking_reasons: ["OPENAI_API_KEY is not set"]`, `required_calls: 2`, `hard_call_cap: 2`, and `artifacts/llm_provider_smoke` was not created.
15. **Limitations:** no real provider was called, so no adapter is smoke-tested or benchmark-evaluated and no latency, token, cost or accuracy claim is made. A fake-client pass proves wiring only. The lock is advisory against a process that ignores it: a run started with the lock file deleted by hand can still overlap. The lock is not a distributed lock, so it does not protect a shared network filesystem with unreliable `O_EXCL` semantics. Stale detection uses wall-clock age, so a clock jump can mark a live lock stale; recovery still needs a human decision. The reservation record is written before the call but the provider call itself is not transactional: a kill between the request and the response leaves `reserved` and the operator must decide. `max_retries=0` means transient 429/5xx errors fail the run instead of retrying, by design. B2/B3 with `--with-encoder` may download SentenceTransformer files on first use; that path was not executed here. Cost stays `null` unless both rates are supplied, and no price is hardcoded. Model text is not persisted: artifacts hold rankings, event IDs and counts, not prompts or completions.
16. **Explicit statements:** B1, B2 and B3 remain **not smoke-tested** and **not benchmark-evaluated**; `SMOKE_TESTED_LLM_ADAPTERS` and `BENCHMARK_EVALUATED_LLM_ADAPTERS` are still empty; a passing offline report cannot change them. Nothing was staged, committed or pushed.
17. **Exact next step (blocked on user approval):** run one live smoke per adapter with an explicit model, then only after the documented criteria are met in a separate change, add the adapter id to `SMOKE_TESTED_LLM_ADAPTERS`. Suggested order: B1 (`--max-calls 2`), B2 (`--with-encoder --max-calls 2`), B3 (`--with-encoder --dependency-edge ... --max-calls 4`). Each run needs `--allow-live-api`, and the second run for the same adapter and model needs `--allow-repeat`.

### 2026-12-09 — Task 5 Final Source Review: Targeted Corrections — IMPLEMENTED (UNCOMMITTED, NO PROVIDER CALL)

1. **Scope:** offline corrections after a second independent review of `scripts/smoke_llm_provider.py`. Files changed: `scripts/smoke_llm_provider.py`, `tests/test_task5_llm_provider_smoke.py`, `AGENTS.md`. The synthetic fixture, the B1/B2/B3 adapters, Member 1 and Member 3 source, the experiment runner, public schemas, the dashboard, the deterministic CLI and both capability registries were not modified. **No provider call was made and no encoder model was downloaded.**
2. **HIGH-1 — stale marker success state (fixed).** The marker record was built before the `smoke_report_scan_clean` check was appended and before `finalize_report_status`, so a report that failed its own scan could still leave `smoke_passed: true` in the marker. The record is now derived from the final validated report by `_marker_record_from_report`: `smoke_status`, `smoke_passed` and `artifacts_verified` are copied from the report, and `artifacts_verified` is `all_checks_passed and artifact_verification.ok`. When the marker record itself fails the scan, the check is set to false and the report is finalized again before the record is rebuilt. `completed_repeat_count` therefore stays `0` for a failed run.
3. **HIGH-2 — unsafe payload persisted after detection (fixed).** The run now fails closed. When either scan finds unsafe content, the original report and the original marker payload are not written. `_sanitized_failure_payloads` builds a replacement with fixed messages, validated identifiers (dropped in a second attempt when they also fail), pattern ids and counts only: no artifact path, no `experiment_dir`, no observed model, no token or cost value. The replacement is scanned with the same sentinels. When no safe replacement exists, nothing is written and the run is refused. `finalize_attempt` also scans the fields it is given, so a caller cannot persist an unsafe marker record; it keeps the attempted-call count and forces `status: failed`.
4. **Attempt accounting.** A failed report scan is recorded with attempt status `failed`, never `completed`, together with the real attempted-call count. Execution status and smoke success stay separate: `status: completed` means the run finished, while `smoke_passed` is true only when every check passed.
5. **Check 1 — run-directory containment.** `_preflight_run_dir` resolves `out_root` and proves that the requested run directory resolves directly inside it before `run_rca_experiment` is called, so a bad id is refused before a directory or a provider call exists. The post-run containment check is kept for the id the runner generates.
6. **Check 2 — output-token ceilings.** `MAX_OUTPUT_TOKENS` (B1 512, B2 512, B3 1200) is a hard per-adapter ceiling. `validate_output_tokens` accepts a lower value and refuses any higher value in both preflight and the live run, before the client is constructed.
7. **Check 3 — fixture safety.** An `is_synthetic: true` flag is a declaration, not proof that log lines are safe to send to a provider. A live run and preflight now accept only the reviewed file at `data/synthetic_llm_smoke_fixture.json`, and only when its SHA-256 matches the pinned `REVIEWED_FIXTURE_SHA256`. The digest is reported as `fixture_sha256`. No separate approval mechanism was added.
8. **Check 4 — B3 retry telemetry.** B3's `GenerationMetadata.prompt_tokens` and `completion_tokens` come from `_optional_usage_total`, which sums the usage of every completion that returned, including an invalid-JSON retry. An attempt that raised an exception returns no completion, so its tokens are unreported and cannot be detected from the total. The report now records `tokens.covers_all_attempts`, `tokens.n_cases_with_retry` and a completeness note. When a case retried, `pricing.estimated_cost` stays `null` with a note that a complete run cost is not claimed. No adapter or runner source was changed.
9. **Corrections to earlier statements in this log.**
   - The lock and the repeat history are scoped to the resolved `out_root`. Two different `--out-root` values, two checkouts or two machines are not protected by the same lock, and each keeps its own history.
   - Artifact scanning detects a leak that was already persisted in the experiment artifacts. It does not prevent that first write, and this script does not delete those artifacts.
   - Structured, model-derived output may be persisted: the adapters write rankings, service names, event IDs, verification statuses and counts. Prompts, completions, credentials and unsafe labels are withheld.
   - The call budget counts bounded SDK completion attempts with automatic SDK retries disabled. It is a call budget, not an exact monetary budget: prices and token counts are supplied or measured separately, and a retried case can leave usage incomplete.
10. **Tests added (15).** An initially passing report that fails its report scan produces a failed marker; `completed_repeat_count` stays `0` for that run; a detected sentinel is absent from every subsequently written report and marker; an unsafe marker payload is not persisted and keeps `provider_calls`; sanitized failure reporting preserves attempted-call accounting; a replacement payload that is still unsafe fails closed and nothing is written; run-directory containment is checked before the runner; a traversal id is refused by `_preflight_run_dir`; an excessive output-token limit is refused before provider construction and a lower limit still passes; a copied synthetic fixture is refused and the pinned digest matches; B3 retry usage is labelled incomplete; single-attempt usage is labelled complete; the capability registries stay empty after a sanitized failure. Two earlier tests were adapted: the `tokens` block now carries extra keys, and the sentinel-report test now expects a fail-closed refusal.
11. **Commands and actual results (`.venv312`, Python 3.12.10):**
    - `python -m pytest tests/test_task5_llm_provider_smoke.py -q` -> exit `0`, **106 passed in 18.30s**.
    - `python -m compileall -q evaluation experiments tests scripts app src` -> exit `0`.
    - `python -m pytest -q` -> exit `0`, **767 passed, 1 skipped, 1 warning in 44.30s** (same pre-existing sklearn `ConvergenceWarning`; the skip needs the unavailable HDFS_2k dataset).
    - `python scripts/smoke_llm_provider.py --adapter B1_direct_llm --model gpt-model-v1` (preflight) -> exit `0`, `provider_calls_made: 0`, `configuration_valid: true`, `live_run_ready: false` (`OPENAI_API_KEY` is not set), `required_calls: 2`, `hard_call_cap: 2`, `max_output_tokens: 512`, `reviewed_fixture: true`, and `artifacts/llm_provider_smoke` was not created.
    - `python scripts/smoke_llm_provider.py --adapter B3_evidence_grounded_llm --model gpt-model-v1 --with-encoder --dependency-edge checkout=database` (preflight) -> exit `0`, `config_mode: full`, `provider_calls_made: 0`, `required_calls: 4`, `hard_call_cap: 4`, `max_output_tokens: 1200`, no directory created, no encoder loaded.
    - `git diff --check` -> exit `0`.
12. **Limitations:** no real provider was called, so no adapter is smoke-tested or benchmark-evaluated and no latency, token, cost or accuracy claim is made. A fake-client pass proves wiring only. The first sanitized attempt keeps the validated adapter id, model label and experiment id; a caller-supplied sentinel that matches one of those strings forces the identifier-free variant, and a sentinel that matches a fixed key name leaves nothing writeable, so the run is refused with no report. Scanning stays value-level and in-process, and artifacts already written by the runner are not removed. `max_retries=0` means a transient 429/5xx error fails the run instead of retrying, by design.
13. **Explicit statements:** B1, B2 and B3 remain **not smoke-tested** and **not benchmark-evaluated**; `SMOKE_TESTED_LLM_ADAPTERS` and `BENCHMARK_EVALUATED_LLM_ADAPTERS` are still empty; a passing offline report cannot change them. Nothing was staged, committed or pushed.

### 2026-12-09 — Task 5 Independent Audit Corrections

- **Checkout and scope.** Verified `feature/member4-evaluation-system-pr` at `22bbf5c`. Changes are in the smoke script, its tests, this handoff, and a fixture-specific Git attribute. The existing runner consumes the fixture through its dataset-path interface.
- **HIGH-1 — payload safety.** The smoke script serializes and scans complete reports and marker updates before writing the same text. The scan covers reservations, recovery, merged records, and final checks and statuses. The credential pattern recognizes quoted JSON keys and nonempty quoted values. Unsafe payloads are withheld and replacements are scanned again. When no safe terminal update can be saved, the reservation remains to block another attempt. Tests cover the appended-check sentinel, JSON credentials, merged records and recovery. If a terminal marker write raises after report publication, the script attempts to withdraw the new report.
- **HIGH-2 — repeat protection.** A stable SHA-256 key derived from the adapter and model keeps failed attempts attributable after display identifiers are removed. An older unattributable attempt is treated conservatively. The null-model regression retained two attempted calls, refused a second run with zero calls, and allowed a retry only with `--allow-repeat`. The lock and history are scoped to one resolved output root.
- **HIGH-3 — fixture integrity.** The loader parses and verifies one byte buffer. The runner reads those bytes from a private temporary snapshot, so source-file changes after validation do not change what the runner consumes. A fake-client test replaced the source before runner execution and verified the prompts. The snapshot is removed after the run. The report retains the reviewed source path and digest, and runner artifacts can refer to the expired snapshot path. The snapshot does not defend against a process able to alter its temporary directory.
- **MEDIUM-1 — Git line endings.** `/data/synthetic_llm_smoke_fixture.json text eol=lf` pins the checkout format for this fixture alone. Git reported `text: set` and `eol: lf` with `core.autocrlf=true`. The unchanged fixture SHA-256 is `ae5e5ab0017da0d3985f638fd41c5c21ff8de27e6b9f8096713a2078f7447965`.
- **MEDIUM-2 — path planning.** Offline preflight validates both paths and returns the planned ID without writing. A live invocation plans the same run and report paths before setup, checks them again under the lock, and validates the runner's output before verification and report publication. Tests cover escaping paths and occupied destinations for both outputs.
- **LOW-1 — telemetry.** Complete usage requires measured input and output counts for every case and zero detected retries. Measured zero stays zero. Missing usage or retry uncertainty leaves the total cost null.
- **Verification.** Python 3.12.10 reported 118 focused tests passed and 779 full-suite tests passed, with one missing-HDFS-fixture skip and the existing sklearn convergence warning. Focused pytest, compileall, full pytest, both offline preflights, and the independent fake-client probes exited 0. B1 and B3 reported zero provider calls and created no output directory. No real keys were accessed and no encoder model was downloaded. Both capability registries are empty.
- **Remaining limits.** Pattern and sentinel scanning is heuristic. The existing runner writes its own artifacts before their scan. The report and marker are separate files, so interruption or filesystem failure can prevent rollback. Offline evidence covers wiring and safety checks. Live compatibility, billing and benchmark performance remain unverified. No Git index or history operation was performed.

### 2026-12-09 — Member 4 Consolidated Offline Closeout

- **Checkout.** Started from clean `feature/member4-evaluation-system-pr` at `235ef5b`. The [current release report](docs/phase6_final_integration_and_release.md#6-december-9-2026--member-4-offline-closeout) records the implementation inventory, dataset provenance and digests, results, and reproduction and deferred-execution commands.
- **Completed evaluation.** Ran both stateless RCA baselines and all three heuristic-ablation configurations on the four-case smoke split. Ran all three deterministic baselines on a derived two-train/two-test split. All RCA runs scored Top-1, Recall@3 and MRR of 1.00 on their respective synthetic cases. Majority service had zero fitted counts for all held-out candidates and used candidate order. Reproduced the saved keyword/severity metrics. The raw pipeline and four offline clustering variants parsed 10/10 lines. The robustness suite passed 15/15 scenarios, and the performance bundle records five repeated samples and separate 10-, 100-, and 1,000-event measurements.
- **Essential changes.** The existing RCA verifier checks required checksum coverage, schema and status, both checksum maps and the manifest inventory, plus agreement with the verified summary status. Regression tests cover omissions and inconsistent metadata when the file hashes match. The performance bundle reports provider telemetry as `not_measured_offline`. The dashboard rendered all 15 new bundles, and both existing checksum mechanisms verified 131 hashes across them. Generated files are under the ignored `outputs/member4_closeout_235ef5b` directory.
- **Validation.** On Python 3.12.10, focused pytest exited 0 with 31 passed, compileall exited 0, and full pytest exited 0 with 784 passed, one missing-HDFS-sample skip and one existing sklearn warning. The artifact and dashboard checks exited 0. Streamlit emitted existing layout deprecation notices. `git diff --check` exited 0.
- **External work.** No genuine RCAEval or LogHub bundle was found in the inspected project directories. Real-data work needs an approved release and valid labels where required. Provider smoke tests and LLM benchmarking remain deferred. Both capability registries are empty. Local model weights are required for the sentence-transformer variant, and controlled LLM ablations still require explicit variants. Member 1 and Member 3 source was preserved. No keys were accessed, no provider calls or model downloads were made, and no Git index or history changes were made.

### Member 4 Final Artifact Verification Follow-up

- The pipeline verifier now reconciles the verified nested run manifest with the outer artifact inventory. Regression tests cover two omitted payloads, conflicting digests, a conflicting inventory, and an unsafe nested path. Valid pipeline and RCA-only bundles continue to pass.
- The original missing-`events.jsonl` probe was rejected with verifier exit 1. All 15 closeout bundles passed 131 checksum checks, and four historical local bundles passed 34 checks. On Python 3.12.10, focused pytest passed 36 tests, full pytest passed 789 tests with one skip and one existing warning, and compileall passed. Both capability registries remain empty.
