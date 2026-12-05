"""Multi-case RCAEval benchmark importer, normalizer, and split-leakage validator.

This module provides a safe, offline, user-supplied dataset import path for
legitimately obtained RCAEval cases. It never downloads external data, never
bypasses access controls, and keeps ground-truth labels strictly separated from
prediction-time ``IncidentInput`` objects.
"""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from evaluation.dataset_loader import (
    VALID_SPLITS,
    LabelAuditReport,
    audit_rca_labels,
    validate_dataset_splits,
)
from evaluation.schemas import IncidentCase, RCADatasetFixture, SplitName
from src.datasets.privacy import redact_log_message


@dataclass(frozen=True)
class SplitValidationResult:
    """Result of validating or assigning train/dev/test splits."""

    train_cases: list[IncidentCase]
    dev_cases: list[IncidentCase]
    test_cases: list[IncidentCase]
    split_methodology: dict[str, Any]


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _validate_case_id(case_id: Any, idx: int) -> str:
    """Validate that case_id is a safe single directory name without traversal."""
    if not isinstance(case_id, str) or not case_id.strip() or case_id != case_id.strip():
        raise ValueError(f"ground_truth entry {idx} has invalid case_id")
    if (
        "\x00" in case_id
        or "/" in case_id
        or "\\" in case_id
        or ":" in case_id
        or case_id in {".", ".."}
        or Path(case_id).is_absolute()
        or Path(case_id).parts != (case_id,)
    ):
        raise ValueError(f"ground_truth entry {idx} has unsafe case_id: {case_id!r}")
    return case_id


def _compute_bundle_sha256(root: Path, files: Sequence[Path]) -> str:
    """Compute a deterministic SHA-256 over sorted relative paths and file contents."""
    root_resolved = root.resolve()
    entries: list[tuple[str, Path]] = []
    for file_path in files:
        resolved = file_path.resolve()
        rel_posix = resolved.relative_to(root_resolved).as_posix()
        entries.append((rel_posix, resolved))
    entries.sort(key=lambda item: item[0])

    digest = hashlib.sha256()
    for rel_posix, resolved in entries:
        file_hash = hashlib.sha256()
        with resolved.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                file_hash.update(block)
        digest.update(rel_posix.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(file_hash.hexdigest().encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _format_normalized_log_line(record: Mapping[str, Any]) -> str:
    """Convert a normalized JSONL record into a canonical log line for ingest_lines."""
    raw_msg = record.get("message")
    if not isinstance(raw_msg, str) or not raw_msg.strip():
        raise ValueError("log record missing non-blank message")
    redacted_msg, _ = redact_log_message(raw_msg)
    msg_clean = " ".join(redacted_msg.splitlines()).strip()

    svc = record.get("service") if "service" in record else record.get("container_name")
    if not isinstance(svc, str) or not svc.strip():
        raise ValueError("log record missing non-blank service/container_name")
    svc_clean = svc.strip()

    ts = record.get("timestamp_iso") if "timestamp_iso" in record else record.get("timestamp")
    if ts is None:
        ts_clean = "1970-01-01T00:00:00Z"
    elif isinstance(ts, str) and ts.strip():
        ts_clean = ts.strip()
    else:
        raise ValueError("log record has invalid timestamp/timestamp_iso")

    sev = record.get("severity")
    if sev is None:
        sev_clean = "INFO"
    elif isinstance(sev, str) and sev.strip():
        sev_clean = sev.strip().upper()
    else:
        raise ValueError("log record has invalid severity")

    return f"{ts_clean} [{sev_clean}] {svc_clean}: {msg_clean}"


def _extract_service_from_line(line: str) -> str | None:
    """Extract service token from canonical '<ts> [<SEV>] <service>: <msg>' lines."""
    if "] " not in line:
        return None
    after_sev = line.split("] ", 1)[1]
    if ": " not in after_sev:
        return None
    svc = after_sev.split(": ", 1)[0].strip()
    return svc or None


def _load_case_log_lines(case_dir: Path, cases_root: Path) -> tuple[list[str], list[str], Path]:
    """Load and privacy-redact log lines for one case directory.

    Returns ``(log_lines, observed_services, resolved_norm_jsonl_path)``.
    """
    resolved_cases_root = cases_root.resolve()
    resolved_case_dir = case_dir.resolve()
    if resolved_case_dir == resolved_cases_root or not _is_within(resolved_case_dir, resolved_cases_root):
        raise ValueError(f"case directory escapes cases root: {case_dir}")
    if not resolved_case_dir.is_dir():
        raise FileNotFoundError(f"case directory does not exist: {resolved_case_dir}")

    norm_jsonl = resolved_case_dir / "normalized_logs.jsonl"
    resolved_norm_jsonl = norm_jsonl.resolve()
    if not _is_within(resolved_norm_jsonl, resolved_case_dir) or not _is_within(
        resolved_norm_jsonl, resolved_cases_root
    ):
        raise ValueError(f"normalized_logs.jsonl escapes case directory: {norm_jsonl}")
    if not resolved_norm_jsonl.is_file():
        raise FileNotFoundError(f"missing normalized_logs.jsonl in {resolved_case_dir}")

    raw_lines = resolved_norm_jsonl.read_text(encoding="utf-8").splitlines()
    non_empty = [line for line in raw_lines if line.strip()]
    if not non_empty:
        raise ValueError(f"normalized_logs.jsonl is empty in {resolved_case_dir}")

    formatted_lines: list[str] = []
    services: list[str] = []
    seen_services: set[str] = set()
    for idx, raw in enumerate(non_empty, start=1):
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"malformed JSONL at line {idx} in {resolved_norm_jsonl.name}: {exc.msg}"
            ) from exc
        if not isinstance(obj, dict):
            raise ValueError(
                f"JSONL line {idx} in {resolved_norm_jsonl.name} must be a JSON object"
            )
        formatted = _format_normalized_log_line(obj)
        formatted_lines.append(formatted)
        svc = _extract_service_from_line(formatted)
        if svc and svc not in seen_services:
            seen_services.add(svc)
            services.append(svc)

    return formatted_lines, sorted(services), resolved_norm_jsonl


def assign_deterministic_splits(
    cases: Sequence[IncidentCase],
    *,
    seed: int = 42,
    group_ids_by_case: Mapping[str, str] | None = None,
    train_ratio: float = 0.6,
    dev_ratio: float = 0.2,
    test_ratio: float = 0.2,
) -> tuple[list[IncidentCase], dict[str, Any]]:
    """Deterministically assign train/dev/test splits without related-case leakage.

    If ``group_ids_by_case`` is provided, all cases sharing a group ID are
    assigned to the same split so related incidents cannot span train and test.
    """
    case_list = list(cases)
    if not case_list:
        raise ValueError("cannot assign splits to an empty case list")
    if abs((train_ratio + dev_ratio + test_ratio) - 1.0) > 1e-6:
        raise ValueError("train_ratio + dev_ratio + test_ratio must equal 1.0")
    if min(train_ratio, dev_ratio, test_ratio) <= 0.0:
        raise ValueError("all split ratios must be positive")

    seen_ids: set[str] = set()
    groups: dict[str, list[IncidentCase]] = {}
    for case in case_list:
        if case.case_id in seen_ids:
            raise ValueError(f"duplicate case_id in split assignment: {case.case_id!r}")
        seen_ids.add(case.case_id)
        gid = (
            group_ids_by_case.get(case.case_id, case.case_id)
            if group_ids_by_case is not None
            else case.case_id
        )
        groups.setdefault(gid, []).append(case)

    sorted_group_ids = sorted(groups.keys())
    if len(sorted_group_ids) < 3:
        raise ValueError(
            "at least 3 distinct incident groups are required to form non-empty train, dev, and test splits"
        )

    rng = random.Random(seed)
    rng.shuffle(sorted_group_ids)

    n_groups = len(sorted_group_ids)
    n_train = max(1, int(round(n_groups * train_ratio)))
    n_dev = max(1, int(round(n_groups * dev_ratio)))
    if n_train + n_dev >= n_groups:
        n_train = max(1, n_groups - 2)
        n_dev = 1

    train_groups = set(sorted_group_ids[:n_train])
    dev_groups = set(sorted_group_ids[n_train : n_train + n_dev])
    test_groups = set(sorted_group_ids[n_train + n_dev :])

    reassigned: list[IncidentCase] = []
    for case in case_list:
        gid = (
            group_ids_by_case.get(case.case_id, case.case_id)
            if group_ids_by_case is not None
            else case.case_id
        )
        split_name: SplitName
        if gid in train_groups:
            split_name = "train"
        elif gid in dev_groups:
            split_name = "dev"
        elif gid in test_groups:
            split_name = "test"
        else:  # pragma: no cover - defensive
            raise RuntimeError(f"unassigned group {gid!r}")
        reassigned.append(case.model_copy(update={"split": split_name}))

    methodology = {
        "mode": "deterministic_grouped_seed",
        "seed": seed,
        "grouped_by": "explicit_group_ids" if group_ids_by_case is not None else "case_id",
        "n_groups": n_groups,
        "ratios": {"train": train_ratio, "dev": dev_ratio, "test": test_ratio},
    }
    return reassigned, methodology


def validate_rcaeval_splits(
    fixture: RCADatasetFixture,
    *,
    group_ids_by_case: Mapping[str, str] | None = None,
    split_methodology: Mapping[str, Any] | None = None,
) -> SplitValidationResult:
    """Validate official or assigned splits and check for related-case leakage."""
    train_cases, test_cases, resolved_eval = validate_dataset_splits(
        fixture,
        require_train=True,
        eval_split="test",
    )
    dev_cases = [c for c in fixture.cases if c.split == "dev"]

    if group_ids_by_case is not None:
        split_groups: dict[str, set[str]] = {"train": set(), "dev": set(), "test": set(), "smoke": set()}
        for case in fixture.cases:
            if not isinstance(case.split, str) or case.split not in VALID_SPLITS:
                raise ValueError(f"invalid split {case.split!r} for case {case.case_id!r}")
            gid = group_ids_by_case.get(case.case_id)
            if gid is not None:
                split_groups[case.split].add(gid)

        split_names = sorted(split_groups)
        for idx, left in enumerate(split_names):
            for right in split_names[idx + 1 :]:
                overlap = sorted(split_groups[left] & split_groups[right])
                if overlap:
                    raise ValueError(
                        f"related-case leakage detected between splits {left!r} and {right!r} on groups: {overlap}"
                    )

    methodology = dict(split_methodology) if split_methodology else {"mode": "official_or_explicit"}
    methodology["resolved_eval_split"] = resolved_eval
    return SplitValidationResult(
        train_cases=train_cases,
        dev_cases=dev_cases,
        test_cases=test_cases,
        split_methodology=methodology,
    )


def load_rcaeval_benchmark_dir(
    dataset_dir: str | Path,
    *,
    seed: int = 42,
    use_official_splits: bool = True,
) -> tuple[RCADatasetFixture, LabelAuditReport, SplitValidationResult]:
    """Load a user-provided multi-case RCAEval bundle into a validated RCADatasetFixture.

    Expected layout under ``dataset_dir``:
    - ``dataset_metadata.json`` (optional metadata: ``dataset_name``, ``dataset_version``,
      ``source``, ``license``, ``is_synthetic``)
    - ``ground_truth.json`` (list of case label objects or ``{"cases": [...]}`` with
      ``case_id``, ``root_cause_service``, optional ``fault_type``, ``split``,
      ``group_id``, ``candidate_services``)
    - ``cases/<case_id>/normalized_logs.jsonl``
    """
    root = Path(dataset_dir).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"RCAEval dataset directory does not exist: {root}")

    gt_path = (root / "ground_truth.json").resolve()
    if not _is_within(gt_path, root):
        raise ValueError(f"ground_truth.json escapes dataset root: {gt_path}")
    if not gt_path.is_file():
        raise FileNotFoundError(f"ground_truth.json not found in {root}")
    try:
        gt_bytes = gt_path.read_bytes()
        gt_raw = json.loads(gt_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid ground_truth.json in {root}: {exc}") from exc

    raw_cases = gt_raw.get("cases") if isinstance(gt_raw, dict) else gt_raw
    if not isinstance(raw_cases, list) or not raw_cases:
        raise ValueError("ground_truth.json must contain a non-empty list of cases")

    cases_root = (root / "cases").resolve()
    if not _is_within(cases_root, root):
        raise ValueError(f"cases directory escapes dataset root: {cases_root}")
    if not cases_root.is_dir():
        raise FileNotFoundError(f"cases directory not found in {root}")

    bundle_files: list[Path] = [gt_path]
    meta_path = (root / "dataset_metadata.json").resolve()
    meta: dict[str, Any] = {}
    if meta_path.exists():
        if not _is_within(meta_path, root):
            raise ValueError(f"dataset_metadata.json escapes dataset root: {meta_path}")
        if not meta_path.is_file():
            raise ValueError(f"dataset_metadata.json is not a regular file in {root}")
        try:
            loaded_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"invalid dataset_metadata.json in {root}: {exc}") from exc
        if not isinstance(loaded_meta, dict):
            raise ValueError("dataset_metadata.json must be a JSON object")
        meta = loaded_meta
        bundle_files.append(meta_path)

    if "is_synthetic" in meta and not isinstance(meta["is_synthetic"], bool):
        raise ValueError("dataset_metadata.json 'is_synthetic' must be a boolean")
    for meta_key in ("dataset_name", "dataset_version", "source", "license"):
        if meta_key in meta and meta[meta_key] is not None:
            if not isinstance(meta[meta_key], str) or not meta[meta_key].strip():
                raise ValueError(f"dataset_metadata.json {meta_key!r} must be a non-blank string")
    if "warning" in meta and meta["warning"] is not None and not isinstance(meta["warning"], str):
        raise ValueError("dataset_metadata.json 'warning' must be a string or null")

    cases: list[IncidentCase] = []
    seen_ids: set[str] = set()
    group_ids_by_case: dict[str, str] = {}
    all_have_official_splits = True

    for idx, entry in enumerate(raw_cases):
        if not isinstance(entry, dict):
            raise ValueError(f"ground_truth entry {idx} must be a JSON object")
        case_id = _validate_case_id(entry.get("case_id"), idx)
        if case_id in seen_ids:
            raise ValueError(f"duplicate case_id in ground_truth.json: {case_id!r}")
        seen_ids.add(case_id)

        raw_rc = entry.get("root_cause_service")
        if not isinstance(raw_rc, str) or not raw_rc.strip():
            raise ValueError(f"case {case_id!r} missing non-blank root_cause_service")
        root_cause_service = raw_rc.strip()

        raw_split = entry.get("split")
        if raw_split is None:
            all_have_official_splits = False
            split_val: SplitName = "smoke"
        else:
            if not isinstance(raw_split, str) or raw_split not in VALID_SPLITS:
                raise ValueError(f"invalid split {raw_split!r} for case {case_id!r}")
            split_val = raw_split

        raw_group = entry.get("group_id")
        if raw_group is not None:
            if not isinstance(raw_group, str) or not raw_group.strip():
                raise ValueError(f"case {case_id!r} has invalid group_id: {raw_group!r}")
            group_ids_by_case[case_id] = raw_group.strip()

        raw_desc = entry.get("description")
        if raw_desc is not None and not isinstance(raw_desc, str):
            raise ValueError(f"case {case_id!r} has invalid description: must be a string")

        raw_fault = entry.get("fault_type")
        if raw_fault is not None and (not isinstance(raw_fault, str) or not raw_fault.strip()):
            raise ValueError(f"case {case_id!r} has invalid fault_type: must be a non-blank string")

        raw_rc_event = entry.get("root_cause_event_id")
        if raw_rc_event is not None and (
            not isinstance(raw_rc_event, str) or not raw_rc_event.strip()
        ):
            raise ValueError(
                f"case {case_id!r} has invalid root_cause_event_id: must be a non-blank string"
            )

        case_dir = cases_root / case_id
        log_lines, observed_services, norm_jsonl_path = _load_case_log_lines(case_dir, cases_root)
        bundle_files.append(norm_jsonl_path)

        explicit_candidates = entry.get("candidate_services")
        if explicit_candidates is not None:
            if not isinstance(explicit_candidates, list) or not explicit_candidates:
                raise ValueError(f"case {case_id!r} has invalid candidate_services")
            candidates: list[str] = []
            seen_candidates: set[str] = set()
            for cand in explicit_candidates:
                if not isinstance(cand, str) or not cand.strip():
                    raise ValueError(
                        f"case {case_id!r} has invalid candidate_services entry: {cand!r}"
                    )
                cand_clean = cand.strip()
                if cand_clean not in seen_candidates:
                    seen_candidates.add(cand_clean)
                    candidates.append(cand_clean)
        else:
            candidates = observed_services

        if root_cause_service not in candidates:
            raise ValueError(
                f"case {case_id!r} root_cause_service {root_cause_service!r} not in candidate_services"
            )

        cases.append(
            IncidentCase(
                case_id=case_id,
                split=split_val,
                description=raw_desc if raw_desc is not None else "",
                fault_type=raw_fault.strip() if raw_fault is not None else None,
                root_cause_service=root_cause_service,
                root_cause_event_id=raw_rc_event.strip() if raw_rc_event is not None else None,
                candidate_services=candidates,
                log_lines=log_lines,
            )
        )

    if use_official_splits and all_have_official_splits:
        methodology: dict[str, Any] = {"mode": "official"}
    else:
        cases, methodology = assign_deterministic_splits(
            cases,
            seed=seed,
            group_ids_by_case=group_ids_by_case or None,
        )

    dataset_name = meta.get("dataset_name")
    dataset_version = meta.get("dataset_version")
    source = meta.get("source")
    license_val = meta.get("license")
    is_synthetic = meta.get("is_synthetic")

    fixture = RCADatasetFixture(
        dataset_name=dataset_name.strip() if isinstance(dataset_name, str) else "RCAEval-RE2",
        dataset_version=dataset_version.strip() if isinstance(dataset_version, str) else "user-provided",
        source=source.strip() if isinstance(source, str) else "https://zenodo.org/records/14590730",
        license=license_val.strip() if isinstance(license_val, str) else "unverified-local-bundle",
        is_synthetic=is_synthetic if isinstance(is_synthetic, bool) else False,
        warning=meta.get("warning"),
        cases=cases,
    )
    split_validation = validate_rcaeval_splits(
        fixture,
        group_ids_by_case=group_ids_by_case or None,
        split_methodology=methodology,
    )
    bundle_sha256 = _compute_bundle_sha256(root, bundle_files)
    audit = audit_rca_labels(fixture, dataset_sha256=bundle_sha256)
    return fixture, audit, split_validation


def build_rcaeval_experiment_extra_params(
    audit: LabelAuditReport,
    split_validation: SplitValidationResult,
    extra_params: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build ExperimentConfig.extra_params with RCAEval split and bundle checksum metadata."""
    merged: dict[str, Any] = dict(extra_params) if extra_params is not None else {}
    merged.setdefault("split_methodology", dict(split_validation.split_methodology))
    merged["dataset_bundle_sha256"] = audit.dataset_sha256
    return merged
