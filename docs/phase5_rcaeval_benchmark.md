# Phase 5: Multi-case RCAEval Benchmark Evaluation

**Status:** **IMPLEMENTATION COMPLETE — REAL BENCHMARK DATA STILL REQUIRED**  
**Owner:** Member 4 — Evaluation & System  

> [!IMPORTANT]
> No real RCAEval benchmark data is bundled in this repository (`data/` contains only synthetic smoke fixtures). No real-world RCAEval benchmark evaluation has been executed or claimed.

## 1. Documented Source & Licensing Status

- **Upstream project:** `https://github.com/phamquiluan/RCAEval`
- **Versioned Zenodo record:** `https://zenodo.org/records/14590730`
- **Paper:** `https://arxiv.org/abs/2412.17015`
- **Hugging Face dataset ID (referenced in `scripts/download_rcaeval_index.py`):** `phamquiluan/RCAEval`
- **License status:** Not verified locally in this repository snapshot. Before downloading or redistributing any external RCAEval release, verify its license and usage terms on the upstream release page (`docs/dataset_card.md`).

## 2. Dataset Acquisition & Expected Directory Structure

When a user legitimately obtains and prepares RCAEval cases (for example using `scripts/download_rcaeval_index.py`, `scripts/download_rcaeval_case.py`, and `src/datasets/rcaeval_adapter.py`), organize the multi-case bundle as:

```text
<dataset_dir>/
  dataset_metadata.json          # optional metadata (dataset_name, dataset_version, source, license, is_synthetic)
  ground_truth.json              # separate ground-truth labels (case_id, root_cause_service, fault_type?, split?, group_id?)
  cases/
    <case_id>/
      normalized_logs.jsonl      # privacy-redacted JSONL records (timestamp_iso, service/container_name, message, severity?)
```

## 3. Data Normalization, Privacy, and Label Separation

- Implemented in `evaluation/rcaeval_loader.py` (`load_rcaeval_benchmark_dir`).
- Each log message is passed through `src.datasets.privacy.redact_log_message()` before forming canonical log lines.
- `candidate_services` is derived from telemetry-observed services (or explicit metadata) and never leaks `root_cause_service`.
- Combined `IncidentCase` records are immediately separated via `case.to_input()` (`IncidentInput`) and `case.to_ground_truth()` (`GroundTruth`) in `evaluation/pipeline_adapter.py`.
- `IncidentInput.context` recursively rejects forbidden ground-truth keys at any depth or casing.

## 4. Split Methodology & Leakage Prevention

- **Official splits:** When `split` (`train`, `dev`, `test`) is present on every case and `use_official_splits=True`, `validate_rcaeval_splits()` verifies unique `case_id`s, valid split names, non-empty `train`/`test` splits, and zero cross-split overlap.
- **Deterministic grouped fallback:** When official splits are absent, `assign_deterministic_splits(..., seed=42, group_ids_by_case=...)` deterministically assigns `train` (60%), `dev` (20%), and `test` (20%) while keeping all cases sharing a `group_id` in the same split.
- **Related-case leakage check:** `validate_rcaeval_splits()` explicitly rejects any split assignment where two splits share a `group_id`.

## 5. Multi-case Baseline Execution & Reproduction

After obtaining a permitted multi-case bundle, run the deterministic baselines through `run_rcaeval_benchmark_experiment` for each of `majority_service`, `first_error_timestamp`, and `keyword_severity`. This entry point records the bundle checksum and split methodology. For an exported `RCADatasetFixture`, the deterministic CLI is:

```powershell
.\.venv312\Scripts\python.exe -m experiments.rca_experiment_runner --suite --dataset <fixture.json> --split test --seed 42
```

Artifacts produced per run (`manifest.json`, `summary.json`, `evaluation.json`, `predictions.jsonl`, `checksums.json`, `run.log`) are automatically discovered by `evaluation/dashboard_data.py` and rendered in `app/dashboard.py`.

## 6. Known Limitations

1. **Real benchmark data not present locally:** Real RCAEval metrics cannot be reported until the user supplies a legitimately downloaded and license-verified RCAEval bundle.
2. **LLM baselines (`B1_direct_llm`, `B2_semantic_only_llm`, `B3_evidence_grounded_llm`):** Implemented through explicit dependency injection. Their offline tests use fake clients. See the [current release closeout](phase6_final_integration_and_release.md#6-december-9-2026--member-4-offline-closeout) for deferred provider verification and benchmark execution.
