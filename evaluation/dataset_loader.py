"""Dataset and ground-truth label loader/auditor for RCA evaluation fixtures."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence, TypeVar

from pydantic import RootModel, TypeAdapter, model_validator

from evaluation.schemas import DatasetMetadata, GroundTruth, IncidentCase, IncidentInput, RCADatasetFixture, SplitName

VALID_SPLITS: frozenset[str] = frozenset({"train", "dev", "test", "smoke"})
EVAL_ONLY_SPLITS: tuple[SplitName, ...] = ("test", "dev")


class ComparisonCase(IncidentInput):
    """Prediction fields with their split, which is removed before invoking an adapter."""

    split: SplitName

    def to_input(self) -> IncidentInput:
        return IncidentInput.model_validate(self.model_dump(exclude={"split"}))


class _ComparisonCases(RootModel[list[ComparisonCase]]):
    @model_validator(mode="after")
    def _validate_unique_cases(self) -> _ComparisonCases:
        if len({case.case_id for case in self.root}) != len(self.root):
            raise ValueError("cases must have unique case_id values")
        return self


@dataclass(frozen=True)
class ComparisonInputs:
    dataset: DatasetMetadata
    train_truths: list[GroundTruth]
    eval_cases: list[ComparisonCase]
    eval_split: str
    split_counts: dict[str, int]


_Case = TypeVar("_Case", IncidentCase, ComparisonCase)


@dataclass(frozen=True)
class LabelAuditReport:
    """Summary of ground-truth label quality, class balance, and split counts."""

    dataset_name: str
    dataset_version: str
    is_synthetic: bool
    dataset_sha256: str
    n_cases: int
    split_counts: dict[str, int]
    root_cause_service_counts: dict[str, int]
    fault_type_counts: dict[str, int]
    n_cases_with_event_id_label: int


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_rca_fixture(
    path: str | Path,
    *,
    split: SplitName | None = None,
) -> tuple[RCADatasetFixture, LabelAuditReport]:
    """Load and validate an RCA dataset fixture and return its label audit report."""
    source = Path(path).resolve()
    if not source.is_file():
        raise FileNotFoundError(f"RCA fixture file does not exist: {source}")
    try:
        raw: Any = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in RCA fixture {source}: {exc.msg}") from exc

    fixture = RCADatasetFixture.model_validate(raw)
    if split is not None:
        filtered = [case for case in fixture.cases if case.split == split]
        if not filtered:
            raise ValueError(f"no cases found for split={split!r} in {source}")
        fixture = fixture.model_copy(update={"cases": filtered})

    audit = audit_rca_labels(fixture, dataset_sha256=_sha256_file(source))
    return fixture, audit


def audit_rca_labels(
    fixture: RCADatasetFixture,
    *,
    dataset_sha256: str = "",
) -> LabelAuditReport:
    """Compute label distribution, split counts, and coverage for a validated fixture."""
    split_counts = dict(sorted(Counter(case.split for case in fixture.cases).items()))
    service_counts = dict(
        sorted(Counter(case.root_cause_service for case in fixture.cases).items())
    )
    fault_counts = dict(
        sorted(
            Counter(
                case.fault_type if case.fault_type is not None else "unspecified"
                for case in fixture.cases
            ).items()
        )
    )
    n_with_event_id = sum(
        1 for case in fixture.cases if case.root_cause_event_id is not None
    )
    return LabelAuditReport(
        dataset_name=fixture.dataset_name,
        dataset_version=fixture.dataset_version,
        is_synthetic=fixture.is_synthetic,
        dataset_sha256=dataset_sha256,
        n_cases=len(fixture.cases),
        split_counts=split_counts,
        root_cause_service_counts=service_counts,
        fault_type_counts=fault_counts,
        n_cases_with_event_id_label=n_with_event_id,
    )


def validate_dataset_splits(
    fixture: RCADatasetFixture,
    *,
    require_train: bool = False,
    eval_split: SplitName | None = None,
) -> tuple[list[IncidentCase], list[IncidentCase], str]:
    """Validate case ID uniqueness, split validity, and train/eval disjointness.

    Returns ``(train_cases, eval_cases, resolved_eval_split)``.
    """
    return _partition_cases(fixture.cases, require_train=require_train, eval_split=eval_split)


def _partition_cases(
    cases: Sequence[_Case], *, require_train: bool, eval_split: SplitName | None
) -> tuple[list[_Case], list[_Case], str]:
    seen_ids: set[str] = set()
    dup_ids: list[str] = []
    by_split: dict[str, list[_Case]] = {name: [] for name in VALID_SPLITS}

    for case in cases:
        if case.case_id in seen_ids:
            dup_ids.append(case.case_id)
        seen_ids.add(case.case_id)
        if case.split not in VALID_SPLITS:
            raise ValueError(f"invalid split assignment {case.split!r} for case {case.case_id!r}")
        by_split[case.split].append(case)

    if dup_ids:
        raise ValueError(f"duplicate case_id values found in dataset: {sorted(set(dup_ids))}")

    split_id_sets = {name: {c.case_id for c in cases} for name, cases in by_split.items()}
    split_names = sorted(split_id_sets)
    for idx, left in enumerate(split_names):
        for right in split_names[idx + 1 :]:
            overlap = sorted(split_id_sets[left] & split_id_sets[right])
            if overlap:
                raise ValueError(
                    f"case_id overlap detected between splits {left!r} and {right!r}: {overlap}"
                )

    train_cases = list(by_split["train"])
    if require_train:
        if not train_cases:
            raise ValueError(
                "No training cases (split='train') found in dataset; "
                "trainable baselines cannot fall back to fitting on evaluation or smoke cases."
            )
        if eval_split is not None:
            if eval_split not in EVAL_ONLY_SPLITS:
                raise ValueError(
                    f"Trainable baselines must evaluate on a disjoint 'dev' or 'test' split, "
                    f"not split={eval_split!r}."
                )
            eval_cases = list(by_split[eval_split])
            if not eval_cases:
                raise ValueError(f"no evaluation cases found for split={eval_split!r}")
            resolved_eval_split: str = eval_split
        else:
            eval_cases = []
            resolved_eval_split = ""
            for candidate_split in EVAL_ONLY_SPLITS:
                if by_split[candidate_split]:
                    eval_cases = list(by_split[candidate_split])
                    resolved_eval_split = candidate_split
                    break
            if not eval_cases:
                raise ValueError(
                    "No disjoint evaluation split ('test' or 'dev') found in dataset; "
                    "smoke-only or train-only fixtures cannot be evaluated by trainable baselines."
                )

        train_ids = {c.case_id for c in train_cases}
        eval_ids = {c.case_id for c in eval_cases}
        overlap = sorted(train_ids & eval_ids)
        if overlap:
            raise ValueError(f"train and eval splits overlap on case_ids: {overlap}")
        return train_cases, eval_cases, resolved_eval_split

    if eval_split is not None:
        eval_cases = list(by_split[eval_split])
        if not eval_cases:
            raise ValueError(f"no cases found for split={eval_split!r}")
        return [], eval_cases, eval_split

    present_splits = [name for name, cases in by_split.items() if cases]
    resolved = present_splits[0] if len(present_splits) == 1 else "mixed"
    return [], list(cases), resolved


def load_comparison_inputs(
    path: Path, *, require_train: bool, eval_split: SplitName | None, separate_labels: bool
) -> ComparisonInputs:
    """Project prediction inputs and validate only training labels before prediction."""
    content = path.read_bytes()
    try:
        raw = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid JSON in RCA comparison dataset {path}") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("cases"), list) or not raw["cases"]:
        raise ValueError("comparison dataset must contain a nonempty cases array")
    input_fields = ComparisonCase.model_fields
    projected = []
    for row in raw["cases"]:
        if not isinstance(row, dict):
            raise ValueError("comparison cases must be objects")
        projected.append({key: row[key] for key in input_fields if key in row})
    cases = _ComparisonCases.model_validate(projected).root
    train_cases, eval_cases, resolved = _partition_cases(
        cases, require_train=require_train, eval_split=eval_split
    )
    by_id = {case.case_id: row for case, row in zip(cases, raw["cases"])}
    label_fields = {"root_cause_service", "root_cause_event_id", "fault_type"}
    if separate_labels and any(label_fields & by_id[case.case_id].keys() for case in eval_cases):
        raise ValueError("held-out labels must be absent from comparison inputs when supplied separately")
    train_truths = [
        IncidentCase.model_validate(by_id[case.case_id]).to_ground_truth() for case in train_cases
    ]
    dataset = DatasetMetadata.model_validate({
        **{key: raw[key] for key in ("dataset_name", "dataset_version", "source", "is_synthetic") if key in raw},
        "split": "smoke" if resolved == "mixed" else resolved,
        "n_cases": len(eval_cases),
        "dataset_sha256": hashlib.sha256(content).hexdigest(),
    })
    return ComparisonInputs(
        dataset, train_truths, eval_cases, resolved, dict(sorted(Counter(case.split for case in cases).items()))
    )


def load_comparison_truths(
    dataset_path: Path, inputs: ComparisonInputs, *, held_out_labels_path: Path | None
) -> tuple[list[GroundTruth], str]:
    """Load independent labels after prediction verification and align exact case IDs."""
    expected = {case.case_id: case.split for case in inputs.eval_cases}
    if held_out_labels_path is not None:
        content = held_out_labels_path.read_bytes()
        truths = TypeAdapter(list[GroundTruth]).validate_json(content)
    else:
        content = dataset_path.read_bytes()
        if hashlib.sha256(content).hexdigest() != inputs.dataset.dataset_sha256:
            raise ValueError("comparison dataset changed after prediction inputs were loaded")
        fixture = RCADatasetFixture.model_validate_json(content)
        truths = [case.to_ground_truth() for case in fixture.cases if case.case_id in expected]
    actual = {truth.case_id: truth.split for truth in truths}
    if len(actual) != len(truths) or actual != expected:
        raise ValueError("held-out labels must match the prediction case IDs and splits exactly")
    return truths, hashlib.sha256(content).hexdigest()
