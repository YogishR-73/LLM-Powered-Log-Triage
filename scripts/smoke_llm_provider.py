"""Preflight or run one real-provider smoke test for a Member 4 LLM adapter.

Default behaviour is preflight only: the adapter id, the synthetic smoke fixture,
the model label, the encoder requirement, the call budget, the pricing arguments,
the experiment id and the repeat eligibility are validated, and no provider call is
made. A live run needs all of:

* ``--allow-live-api``;
* an explicit ``--model``;
* ``OPENAI_API_KEY`` in the process environment;
* ``openai`` installed.

The script builds the provider client itself (``OpenAI(max_retries=0)`` wrapped in
``OpenAIChatClient``) and passes it to the experiment runner through
``LLMAdapterInjection``. The runner therefore still creates no provider client and
downloads no model. The budget bounds SDK completion attempts, and automatic SDK
retries are disabled, so one ``complete()`` call is one SDK completion attempt.
Wire-level HTTP attempts are not measured.

Nothing here changes ``evaluation/capabilities.py``. A passing report is one
piece of evidence for a later capability change, never a benchmark result, and a
fake client supplied by tests cannot produce a passing live report.

Attempt tracking
----------------
A live run writes an attempt reservation to the repeat marker *before* the first
provider call, and updates that record to its final outcome in a ``finally`` block.
A reservation that is never resolved (for example after a forced process kill)
keeps blocking another live attempt until the operator confirms that no run is
active and passes ``--recover-stale-attempt``. An incomplete attempt is never
recorded as a success.

Concurrency
-----------
Live runs are serialised across processes by an exclusive lock file
(``<out_root>/.smoke.lock``) created with ``O_CREAT | O_EXCL``, which is atomic on
Windows and Linux. The marker is only read and written while the lock is held, so
two adapters or models cannot lose each other's records. ``--allow-repeat`` never
bypasses the lock. Stale-lock recovery is manual and documented: if a run was
killed, confirm that no smoke process is active, delete the lock file, and retry.
A lock older than ``LOCK_STALE_SECONDS`` is reported as stale so the operator knows
which case applies.

Artifacts are written by ``experiments.rca_experiment_runner.run_rca_experiment``.
The repeat marker, the lock file and the smoke report live beside the run
directories, so they are outside every experiment directory and outside its
checksums.

Fail-closed reporting
---------------------
Serialized reports and complete marker updates are scanned before they are written. When
the scan finds unsafe content, the original payload is withheld and a minimal
sanitized failure record is written instead: fixed messages, validated
identifiers, pattern ids and counts only. The replacement is scanned again, and
nothing is written when it is also unsafe. Scanning detects a leak that was
already persisted in the experiment artifacts; it does not prevent that first
write, and this script never deletes experiment artifacts.

Fixture restriction
-------------------
A live run may only use the reviewed synthetic fixture at
``data/synthetic_llm_smoke_fixture.json`` with the pinned SHA-256 digest. The
runner reads a temporary copy of the exact bytes validated by this script. An
``is_synthetic`` flag alone does not prove that log lines are safe to send to a
provider.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

# Make direct execution via `python scripts/smoke_llm_provider.py` work.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from evaluation.schemas import IncidentCase, RCADatasetFixture
from experiments.rca_experiment_runner import (
    LLM_RCA_BASELINES,
    ExperimentConfig,
    LLMAdapterInjection,
    _bounded_identifier_label,
    generate_experiment_id,
    run_rca_experiment,
    verify_experiment_dir,
)

DEFAULT_DATASET = Path("data/synthetic_llm_smoke_fixture.json")
DEFAULT_OUT_ROOT = Path("artifacts") / "llm_provider_smoke"
MARKER_FILENAME = "_smoke_calls.json"
LOCK_FILENAME = ".smoke.lock"
MARKER_SCHEMA_VERSION = 1
REPORT_SCHEMA_VERSION = 2

# A lock or a reservation older than this is reported as stale. Recovery is still
# an explicit operator action; nothing is recovered automatically.
LOCK_STALE_SECONDS = 3600.0
RESERVATION_STALE_SECONDS = 3600.0

MAX_EXPERIMENT_ID_LEN = 64

# Hard per-invocation SDK completion-attempt budgets. B1 and B2 make one call per
# case. B3 uses Member 3's generator, which may retry once per case.
CALL_LIMITS: dict[str, int] = {
    "B1_direct_llm": 2,
    "B2_semantic_only_llm": 2,
    "B3_evidence_grounded_llm": 4,
}
B3_MAX_ATTEMPTS_PER_CASE = 2
DEFAULT_MAX_OUTPUT_TOKENS: dict[str, int] = {
    "B1_direct_llm": 512,
    "B2_semantic_only_llm": 512,
    "B3_evidence_grounded_llm": 1200,
}
# Hard per-adapter output-token ceilings. A live run may lower the value but never
# raise it above the audited limit.
MAX_OUTPUT_TOKENS: dict[str, int] = dict(DEFAULT_MAX_OUTPUT_TOKENS)
DEFAULT_TIMEOUT_SECONDS = 20.0

# The only fixture a live run may use. The digest pins the reviewed content, so a
# user-supplied ``is_synthetic`` flag cannot authorise arbitrary log lines.
REVIEWED_FIXTURE_PATH = PROJECT_ROOT / "data" / "synthetic_llm_smoke_fixture.json"
REVIEWED_FIXTURE_SHA256 = (
    "ae5e5ab0017da0d3985f638fd41c5c21ff8de27e6b9f8096713a2078f7447965"
)
_RUN_STATUSES = frozenset({"completed", "failed", "partial"})
_CONFIG_MODES = frozenset({"full", "partial_b3"})

_VERIFIED_STATUSES = frozenset({"verified", "partially_verified"})
_SUPPORTED_HYPOTHESIS_STATUSES = frozenset({"supported", "partially_supported"})

# Attempt statuses. `reserved` is written before the first provider call and is
# replaced by one of the terminal statuses. `no_calls` means the attempt stopped
# before any provider call, so it does not block a later run. `recovered` is a
# stale reservation that the operator explicitly released.
_ATTEMPT_STATUSES = frozenset({"reserved", "completed", "failed", "aborted"})
_TERMINAL_STATUSES = frozenset({"completed", "failed", "aborted", "no_calls", "recovered"})

_EXPERIMENT_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_WINDOWS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{index}" for index in range(1, 10)}
    | {f"LPT{index}" for index in range(1, 10)}
)

# Credential-shaped and provider-shaped strings. Each pattern is matched against
# artifact text; only the pattern id and the number of matches are reported.
# Credential assignments match exact key names, nonempty quoted values and
# unquoted values of at least eight characters.
_SCAN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}")),
    ("huggingface_token", re.compile(r"\bhf_[A-Za-z0-9]{16,}")),
    ("bearer_header", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{12,}")),
    (
        "key_assignment",
        re.compile(
            r"(?i)\b(api[_-]?key|access[_-]?token|client[_-]?secret|authorization)"
            r"(?![A-Za-z0-9_])[\"']?\s*[:=]\s*(?:"
            r'"(?:[^"\\\r\n]|\\.)+"|\x27[^\x27\r\n]+\x27|[A-Za-z0-9._\-]{8,})'
        ),
    ),
    ("provider_url", re.compile(r"https?://[^\s\"'<>]+")),
)


class SmokeRefused(RuntimeError):
    """A smoke run was refused before any provider call was made.

    Messages are static text, capability ids and validated identifiers only; no
    credential, prompt text or provider exception text is included.
    """


class SmokeBudgetExceeded(RuntimeError):
    """The hard per-invocation provider-call budget was exhausted."""


class UnsafePayload(SmokeRefused):
    """A finished JSON document failed the scan and must stay in memory."""

    def __init__(self, findings: list[dict[str, Any]]) -> None:
        super().__init__("a payload failed the secret-safety scan; nothing was written")
        self.findings = findings


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_utc(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp; an unknown or malformed value returns None."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _require_positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise SmokeRefused(f"{name} must be a positive integer")
    return value


def _require_finite_positive(value: Any, name: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        or float(value) <= 0.0
    ):
        raise SmokeRefused(f"{name} must be a finite positive number")
    return float(value)


def _require_finite_non_negative(value: Any, name: str) -> float:
    """Accept a finite price of zero; reject negative, NaN and infinite values."""
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        or float(value) < 0.0
    ):
        raise SmokeRefused(f"{name} must be a finite non-negative number")
    return float(value)


def adapter_call_limit(adapter_id: str) -> int:
    """Return the hard SDK completion-attempt budget for one adapter id."""
    try:
        return CALL_LIMITS[adapter_id]
    except KeyError as exc:
        raise SmokeRefused(
            "adapter must be one of: " + ", ".join(sorted(CALL_LIMITS))
        ) from exc


def validate_output_tokens(adapter_id: str, value: int | None) -> int:
    """Return the output-token ceiling, or refuse a value above the audited limit.

    A live run may lower the ceiling, but never raise it: the audited limits are
    the only values that were reviewed for this smoke test.
    """
    try:
        cap = MAX_OUTPUT_TOKENS[adapter_id]
    except KeyError as exc:
        raise SmokeRefused(
            "adapter must be one of: " + ", ".join(sorted(MAX_OUTPUT_TOKENS))
        ) from exc
    tokens = _require_positive_int(
        value if value is not None else DEFAULT_MAX_OUTPUT_TOKENS[adapter_id],
        "max_output_tokens",
    )
    if tokens > cap:
        raise SmokeRefused(
            f"max_output_tokens for {adapter_id} must not exceed its audited "
            f"ceiling of {cap}"
        )
    return tokens


def require_adapter_id(adapter_id: str) -> str:
    """Return a supported LLM adapter id or refuse the run."""
    if adapter_id not in LLM_RCA_BASELINES or adapter_id not in CALL_LIMITS:
        raise SmokeRefused(
            "adapter must be one of: " + ", ".join(sorted(LLM_RCA_BASELINES))
        )
    return adapter_id


def require_model_label(model: Any) -> str:
    """Return an allowlisted model label, or refuse the run.

    The label is written into ``config.extra_params`` and into the repeat marker,
    so it is validated with the same conservative allowlist the runner uses for
    provider-supplied labels.
    """
    if not isinstance(model, str) or not model.strip():
        raise SmokeRefused("an explicit --model identifier is required")
    label = _bounded_identifier_label(model)
    if label is None:
        raise SmokeRefused(
            "model identifier is not an allowlisted short identifier "
            "(ASCII letters, digits, dot, underscore or hyphen)"
        )
    return label


def required_calls(adapter_id: str, n_cases: int) -> int:
    """Return the minimum budget that can cover every smoke case once.

    B3's generator may retry once per case, so its minimum is two calls per case.
    """
    per_case = B3_MAX_ATTEMPTS_PER_CASE if adapter_id == "B3_evidence_grounded_llm" else 1
    return per_case * _require_positive_int(n_cases, "n_cases")


def validate_experiment_id(value: Any) -> str:
    """Return a safe experiment id, or refuse the run.

    Rejects traversal, absolute paths, path separators, Windows reserved device
    names, trailing dots or spaces, leading dots and every character outside
    ``[A-Za-z0-9._-]``.
    """
    if not isinstance(value, str) or not value:
        raise SmokeRefused("experiment_id must be a non-empty string")
    if value != value.strip():
        raise SmokeRefused("experiment_id must not start or end with whitespace")
    if len(value) > MAX_EXPERIMENT_ID_LEN:
        raise SmokeRefused(
            f"experiment_id must be at most {MAX_EXPERIMENT_ID_LEN} characters"
        )
    if "/" in value or "\\" in value:
        raise SmokeRefused("experiment_id must not contain a path separator")
    if value in {".", ".."} or value.startswith("."):
        raise SmokeRefused("experiment_id must not start with a dot")
    if value.endswith(".") or value.endswith(" "):
        raise SmokeRefused("experiment_id must not end with a dot or a space")
    if not _EXPERIMENT_ID_RE.fullmatch(value):
        raise SmokeRefused(
            "experiment_id must use ASCII letters, digits, dot, underscore or "
            "hyphen and start with a letter or digit"
        )
    if value.split(".")[0].upper() in _WINDOWS_RESERVED_NAMES:
        raise SmokeRefused("experiment_id must not be a Windows reserved device name")
    return value


def _contained_child(root: str | Path, name: str) -> Path:
    """Return ``root/name`` only when it resolves directly inside ``root``."""
    base = Path(root).resolve()
    target = (base / name).resolve()
    if target.parent != base:
        raise SmokeRefused("the resolved output path escapes out_root")
    return target


def _plan_outputs(
    out_root: str | Path, experiment_id: str | None, adapter_id: str
) -> tuple[Path, Path, Path]:
    """Validate the exact run and report paths without creating them."""
    root = Path(out_root).resolve()
    if root.exists() and not root.is_dir():
        raise SmokeRefused("the smoke output root is not a directory")
    if experiment_id is None:
        experiment_id = generate_experiment_id(f"baseline_{adapter_id}")
    name = validate_experiment_id(experiment_id)
    run_dir = _unused_output(root, name)
    report_path = _unused_output(root, f"{name}.smoke_report.json")
    return root, run_dir, report_path


def _unused_output(root: Path, name: str) -> Path:
    target = _contained_child(root, name)
    if target != root / name or target.exists() or target.is_symlink():
        raise SmokeRefused("the planned smoke output path already exists")
    return target


def _marker_record_from_report(
    report: Mapping[str, Any],
    *,
    experiment: str,
    out_dir: str | Path,
    artifact_verification: Mapping[str, Any],
    calls: int,
    max_calls: int,
) -> dict[str, Any]:
    """Derive the marker record from the final validated report.

    The report is the only source of ``smoke_status``, ``smoke_passed`` and
    ``artifacts_verified``, so the marker can never claim a pass that the final
    report does not show.
    """
    passed = report.get("all_checks_passed") is True
    return {
        "adapter_id": report.get("adapter_id"),
        "requested_model": report.get("requested_model"),
        "experiment_id": experiment,
        "experiment_dir": str(out_dir),
        "config_mode": report.get("config_mode"),
        "run_status": report.get("run_status"),
        "smoke_status": report.get("smoke_status"),
        "smoke_passed": passed,
        "artifacts_verified": passed and bool(artifact_verification.get("ok")),
        "provider_calls": calls,
        "max_calls": max_calls,
        "report_scan_clean": bool((report.get("report_scan") or {}).get("clean")),
    }


class BudgetedLLMClient:
    """Count provider calls and refuse every call after the configured budget.

    The check-and-increment is guarded by a lock, so concurrent callers cannot
    exceed the budget. A call is counted before it is attempted, so a failing call
    still consumes budget.
    """

    def __init__(self, client: Any, *, max_calls: int) -> None:
        if not callable(getattr(client, "complete", None)):
            raise TypeError("client must implement LLMClient.complete")
        self._client = client
        self.max_calls = _require_positive_int(max_calls, "max_calls")
        self.calls = 0
        self._lock = threading.Lock()

    @property
    def model(self) -> Any:
        return getattr(self._client, "model", None)

    def complete(
        self,
        *,
        messages: Sequence[Mapping[str, str]],
        response_format: Mapping[str, Any],
        temperature: float = 0.0,
    ) -> Any:
        with self._lock:
            if self.calls >= self.max_calls:
                raise SmokeBudgetExceeded(
                    "provider call budget exhausted "
                    f"({self.max_calls} calls); this run is capped"
                )
            self.calls += 1
        return self._client.complete(
            messages=messages,
            response_format=response_format,
            temperature=temperature,
        )


# --------------------------------------------------------------------------- #
# Marker, lock and attempt tracking
# --------------------------------------------------------------------------- #


def marker_path(out_root: str | Path) -> Path:
    """Return the repeat-marker path, kept outside every experiment directory."""
    return Path(out_root).resolve() / MARKER_FILENAME


def lock_path(out_root: str | Path) -> Path:
    """Return the live-run lock path, kept outside every experiment directory."""
    return Path(out_root).resolve() / LOCK_FILENAME


def load_marker(path: str | Path) -> dict[str, Any]:
    """Load the repeat marker; an unreadable marker refuses a live run."""
    marker = Path(path)
    if not marker.exists():
        return {"schema_version": MARKER_SCHEMA_VERSION, "runs": []}
    if not marker.is_file():
        raise SmokeRefused("the smoke repeat marker is not a file; fix it before a live run")
    try:
        raw = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SmokeRefused(
            "the smoke repeat marker is unreadable "
            f"({type(exc).__name__}); fix or remove it before a live run"
        ) from exc
    if (
        not isinstance(raw, dict)
        or raw.get("schema_version") != MARKER_SCHEMA_VERSION
        or not isinstance(raw.get("runs"), list)
        or any(not isinstance(record, dict) for record in raw["runs"])
    ):
        raise SmokeRefused(
            "the smoke repeat marker has an unexpected shape; fix or remove it "
            "before a live run"
        )
    return raw


def _json_text(payload: Any) -> str:
    return (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        + "\n"
    )


def _checked_json(payload: Any, *, sentinels: Sequence[str]) -> str:
    text = _json_text(payload)
    findings = scan_text(text, sentinels=sentinels)
    if findings:
        raise UnsafePayload(findings)
    return text


def write_json_atomic(
    path: str | Path, payload: Any, *, sentinels: Sequence[str] = ()
) -> None:
    """Scan the complete serialized JSON before writing it atomically."""
    _write_text_atomic(path, _checked_json(payload, sentinels=sentinels))


def _write_text_atomic(path: str | Path, text: str) -> None:
    """Write already checked text without serializing or changing it again."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=".smoke-", suffix=".tmp", dir=str(target.parent)
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _record_status(record: Mapping[str, Any]) -> str:
    """Return the attempt status of one marker record.

    A record written before attempt tracking existed has no ``status``; it counts
    as a completed attempt when it recorded a provider call, and as ``no_calls``
    otherwise.
    """
    status = record.get("status")
    if isinstance(status, str) and status:
        return status
    calls = record.get("provider_calls")
    if isinstance(calls, int) and not isinstance(calls, bool) and calls > 0:
        return "completed"
    return "no_calls"


def _attempt_key(adapter_id: str, model: str) -> str:
    identity = json.dumps([adapter_id, model], separators=(",", ":")).encode("ascii")
    return hashlib.sha256(identity).hexdigest()


def _matching_runs(
    marker: Mapping[str, Any], adapter_id: str, model: str
) -> list[dict[str, Any]]:
    key = _attempt_key(adapter_id, model)
    return [
        record
        for record in marker.get("runs", [])
        if record.get("attempt_key") == key
        or (record.get("adapter_id") == adapter_id and record.get("requested_model") == model)
        # Older sanitized markers may have no identity. Treat them conservatively.
        or (
            not record.get("attempt_key")
            and (not record.get("adapter_id") or not record.get("requested_model"))
        )
    ]


def _attempts(
    marker: Mapping[str, Any], adapter_id: str, model: str
) -> list[dict[str, Any]]:
    """Return every attempt that may have reached the provider."""
    return [
        record
        for record in _matching_runs(marker, adapter_id, model)
        if _record_status(record) in _ATTEMPT_STATUSES
    ]


def completed_repeat_count(
    marker: Mapping[str, Any], adapter_id: str, model: str
) -> int:
    """Count completed repeats: a successful run with verified artifacts only."""
    return sum(
        1
        for record in _matching_runs(marker, adapter_id, model)
        if _record_status(record) == "completed"
        and record.get("smoke_passed") is True
        and record.get("artifacts_verified") is True
    )


def stale_reservations(
    marker: Mapping[str, Any],
    adapter_id: str,
    model: str,
    *,
    now: datetime | None = None,
    stale_after: float = RESERVATION_STALE_SECONDS,
) -> list[dict[str, Any]]:
    """Return unresolved reservations older than ``stale_after`` seconds."""
    current = now or datetime.now(timezone.utc)
    stale: list[dict[str, Any]] = []
    for record in _matching_runs(marker, adapter_id, model):
        if _record_status(record) != "reserved":
            continue
        reserved_at = _parse_utc(record.get("reserved_at_utc") or record.get("recorded_at_utc"))
        if reserved_at is None:
            stale.append(record)
            continue
        if (current - reserved_at).total_seconds() > stale_after:
            stale.append(record)
    return stale


def guard_repeat(
    marker: Mapping[str, Any],
    adapter_id: str,
    model: str,
    *,
    allow_repeat: bool,
    recover_stale_attempt: bool = False,
    now: datetime | None = None,
    stale_after: float = RESERVATION_STALE_SECONDS,
) -> int:
    """Refuse an accidental second provider run for the same adapter and model.

    An unresolved reservation blocks the run even when ``--allow-repeat`` is given;
    only an explicit stale-attempt recovery releases it.
    """
    stale = stale_reservations(marker, adapter_id, model, now=now, stale_after=stale_after)
    if stale and not recover_stale_attempt:
        raise SmokeRefused(
            f"an unresolved attempt reservation exists for {adapter_id} with model "
            f"{model!r}; confirm that no smoke run is active, then pass "
            "--recover-stale-attempt"
        )
    stale_ids = {record.get("reservation_id") for record in stale}
    active = [
        record
        for record in _matching_runs(marker, adapter_id, model)
        if _record_status(record) == "reserved"
        and record.get("reservation_id") not in stale_ids
    ]
    if active:
        raise SmokeRefused(
            f"an active attempt reservation exists for {adapter_id} with model "
            f"{model!r}; another live smoke run may be in progress"
        )
    attempts = _attempts(marker, adapter_id, model)
    completed = completed_repeat_count(marker, adapter_id, model)
    if attempts and not allow_repeat:
        label = "a verified smoke pass" if completed else "a previous provider attempt"
        raise SmokeRefused(
            f"{label} already exists for {adapter_id} with model {model!r}; "
            "pass --allow-repeat to acknowledge repeated provider calls"
        )
    return completed


def record_smoke_run(path: str | Path, record: Mapping[str, Any]) -> dict[str, Any]:
    """Append one run record to the marker and return the updated marker.

    The caller must hold the live-run lock; ``run_smoke`` uses
    :func:`reserve_attempt` and :func:`finalize_attempt` instead.
    """
    marker = load_marker(path)
    runs = list(marker["runs"])
    entry = dict(record)
    entry.setdefault("status", "completed")
    entry.setdefault("updated_at_utc", _utc_now())
    runs.append(entry)
    updated = {"schema_version": MARKER_SCHEMA_VERSION, "runs": runs}
    write_json_atomic(path, updated)
    return updated


def reserve_attempt(
    path: str | Path, record: Mapping[str, Any], *, sentinels: Sequence[str] = ()
) -> str:
    """Persist an attempt reservation before any provider call and return its id."""
    marker = load_marker(path)
    runs = list(marker["runs"])
    reservation_id = uuid.uuid4().hex
    entry = dict(record)
    entry["attempt_key"] = _attempt_key(entry["adapter_id"], entry["requested_model"])
    entry["reservation_id"] = reservation_id
    entry["status"] = "reserved"
    entry["reserved_at_utc"] = _utc_now()
    entry["updated_at_utc"] = entry["reserved_at_utc"]
    entry["provider_calls"] = 0
    entry.setdefault("smoke_passed", False)
    entry.setdefault("artifacts_verified", False)
    entry.setdefault("smoke_status", "not_run")
    runs.append(entry)
    payload = {"schema_version": MARKER_SCHEMA_VERSION, "runs": runs}
    try:
        write_json_atomic(path, payload, sentinels=sentinels)
    except UnsafePayload:
        runs[-1] = _minimal_attempt(entry, status="reserved", provider_calls=0)
        write_json_atomic(path, payload, sentinels=sentinels)
    return reservation_id


def _minimal_attempt(
    record: Mapping[str, Any], *, status: str, provider_calls: int
) -> dict[str, Any]:
    """Preserve only reservation identity and observed attempt accounting."""
    return {
        "reservation_id": record.get("reservation_id"),
        "attempt_key": record.get("attempt_key"),
        "reserved_at_utc": record.get("reserved_at_utc"),
        "updated_at_utc": _utc_now(),
        "status": status,
        "adapter_id": None,
        "requested_model": None,
        "provider_calls": provider_calls,
        "smoke_passed": False,
        "artifacts_verified": False,
        "smoke_status": "failed" if status == "failed" else "not_run",
    }


def finalize_attempt(
    path: str | Path,
    reservation_id: str,
    *,
    status: str,
    error_category: str | None = None,
    provider_calls: int = 0,
    sentinels: Sequence[str] = (),
    before_write: Callable[[], None] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    """Replace a reservation with its final outcome.

    ``status`` must be a terminal status. An incomplete attempt can never be
    recorded as a success: only ``completed`` keeps the caller's ``smoke_passed``
    value, and every other status forces ``smoke_passed`` and
    ``artifacts_verified`` to false.

    Scan the merged marker after adding all final fields. When both a report and a
    marker are pending, the caller coordinates their fallback if either scan fails.
    """
    if status not in _TERMINAL_STATUSES:
        raise ValueError(f"status must be one of: {', '.join(sorted(_TERMINAL_STATUSES))}")
    marker = load_marker(path)
    runs = list(marker["runs"])
    index = next(
        (i for i, item in enumerate(runs) if item.get("reservation_id") == reservation_id),
        None,
    )
    if index is None:
        raise SmokeRefused("the reserved attempt is missing from the smoke marker")
    reservation = runs[index]
    record = {**reservation, **fields, "attempt_key": reservation.get("attempt_key")}
    record["status"] = status
    record["error_category"] = error_category
    record["provider_calls"] = int(provider_calls)
    record["updated_at_utc"] = _utc_now()
    if status == "completed":
        record["smoke_passed"] = record.get("smoke_passed") is True
        record["artifacts_verified"] = record.get("artifacts_verified") is True
        record.setdefault("smoke_status", "failed")
    else:
        record["smoke_passed"] = False
        record["artifacts_verified"] = False
        record["smoke_status"] = "failed" if status == "failed" else "not_run"
    runs[index] = record
    payload = {"schema_version": MARKER_SCHEMA_VERSION, "runs": runs}
    try:
        text = _checked_json(payload, sentinels=sentinels)
    except UnsafePayload as exc:
        if before_write is not None:
            raise
        status = "failed" if provider_calls or status == "completed" else status
        record = _minimal_attempt(reservation, status=status, provider_calls=provider_calls)
        record.update(
            error_category="marker_scan",
            max_calls=fields.get("max_calls") if type(fields.get("max_calls")) is int else None,
            report_scan_clean=False,
            report_scan_findings=_aggregate_findings(exc.findings),
            sanitized=True,
        )
        runs[index] = record
        try:
            text = _checked_json(payload, sentinels=sentinels)
        except UnsafePayload:
            record = _minimal_attempt(reservation, status=status, provider_calls=provider_calls)
            runs[index] = record
            text = _checked_json(payload, sentinels=sentinels)
    if before_write is not None:
        before_write()
    _write_text_atomic(path, text)
    return record


def recover_stale_reservations(
    path: str | Path,
    adapter_id: str,
    model: str,
    *,
    now: datetime | None = None,
    stale_after: float = RESERVATION_STALE_SECONDS,
    sentinels: Sequence[str] = (),
) -> int:
    """Mark stale reservations as recovered so a new live attempt may start."""
    marker = load_marker(path)
    stale = stale_reservations(marker, adapter_id, model, now=now, stale_after=stale_after)
    if not stale:
        return 0
    stale_ids = {record.get("reservation_id") for record in stale}
    runs = list(marker["runs"])
    recovered = 0
    for record in runs:
        if record.get("reservation_id") in stale_ids:
            record["status"] = "recovered"
            record["recovered_at_utc"] = _utc_now()
            record["updated_at_utc"] = record["recovered_at_utc"]
            record["smoke_passed"] = False
            record["artifacts_verified"] = False
            record["smoke_status"] = "not_run"
            recovered += 1
    payload = {"schema_version": MARKER_SCHEMA_VERSION, "runs": runs}
    try:
        write_json_atomic(path, payload, sentinels=sentinels)
    except UnsafePayload:
        for index, record in enumerate(runs):
            if record.get("reservation_id") in stale_ids:
                runs[index] = _minimal_attempt(
                    record, status="recovered", provider_calls=record["provider_calls"]
                )
        write_json_atomic(path, payload, sentinels=sentinels)
    return recovered


def read_lock(
    path: str | Path,
    *,
    now: datetime | None = None,
    stale_after: float = LOCK_STALE_SECONDS,
) -> dict[str, Any]:
    """Read the live-run lock without creating or changing anything."""
    target = Path(path)
    if not target.exists():
        return {
            "present": False,
            "stale": False,
            "pid": None,
            "token": None,
            "age_seconds": None,
        }
    raw: Any = {}
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    created = _parse_utc(raw.get("created_at_utc"))
    current = now or datetime.now(timezone.utc)
    age = (current - created).total_seconds() if created is not None else None
    return {
        "present": True,
        "stale": age is None or age > stale_after,
        "pid": raw.get("pid") if isinstance(raw.get("pid"), int) else None,
        "token": raw.get("token") if isinstance(raw.get("token"), str) else None,
        "age_seconds": age,
    }


class SmokeLock:
    """Cross-process exclusive lock for live smoke runs.

    The lock file is created with ``O_CREAT | O_EXCL``, which is atomic on Windows
    and Linux. A lock that cannot be read, or that is older than ``stale_after``,
    is reported as stale; recovery stays a manual operator action.
    """

    def __init__(
        self,
        path: str | Path,
        *,
        stale_after: float = LOCK_STALE_SECONDS,
        now: datetime | None = None,
    ) -> None:
        self.path = Path(path)
        self.stale_after = float(stale_after)
        self._now = now
        self._token = uuid.uuid4().hex
        self._held = False

    def acquire(self) -> "SmokeLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "token": self._token,
            "pid": os.getpid(),
            "created_at_utc": _utc_now(),
        }
        text = json.dumps(payload, sort_keys=True) + "\n"
        try:
            descriptor = os.open(
                str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
            )
        except FileExistsError:
            info = read_lock(self.path, now=self._now, stale_after=self.stale_after)
            if info["stale"]:
                raise SmokeRefused(
                    f"a stale smoke lock exists at {self.path}; confirm that no live "
                    "smoke run is active, delete the lock file, and retry"
                ) from None
            raise SmokeRefused(
                f"another live smoke run holds the lock at {self.path}; wait for it "
                "to finish"
            ) from None
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
        except BaseException:
            try:
                os.unlink(self.path)
            except OSError:
                pass
            raise
        self._held = True
        return self

    def release(self) -> None:
        if not self._held:
            return
        self._held = False
        try:
            info = read_lock(self.path)
            if info.get("token") == self._token:
                os.unlink(self.path)
        except OSError:
            pass

    def __enter__(self) -> "SmokeLock":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.release()


@contextmanager
def smoke_lock(
    out_root: str | Path,
    *,
    stale_after: float = LOCK_STALE_SECONDS,
) -> Iterator[SmokeLock]:
    """Hold the exclusive live-run lock for the duration of the block."""
    lock = SmokeLock(lock_path(out_root), stale_after=stale_after)
    lock.acquire()
    try:
        yield lock
    finally:
        lock.release()


# --------------------------------------------------------------------------- #
# Scanning
# --------------------------------------------------------------------------- #


def scan_text(text: str, *, sentinels: Sequence[str] = ()) -> list[dict[str, Any]]:
    """Return pattern ids and match counts for one text; never the matched text."""
    findings: list[dict[str, Any]] = []
    for pattern_id, pattern in _SCAN_PATTERNS:
        count = len(pattern.findall(text))
        if count:
            findings.append({"pattern_id": pattern_id, "count": count})
    for index, sentinel in enumerate(sentinels):
        if sentinel and sentinel in text:
            findings.append(
                {"pattern_id": f"supplied_sentinel_{index}", "count": text.count(sentinel)}
            )
    return findings


def scan_artifacts(
    root: str | Path,
    *,
    sentinels: Sequence[str] = (),
) -> dict[str, Any]:
    """Scan artifact text for credential-shaped strings, provider URLs and sentinels.

    Findings report the artifact path, a pattern id and a match count only. The
    matched text is never included in the result, so a scan report cannot leak the
    value it detected.
    """
    directory = Path(root)
    findings: list[dict[str, Any]] = []
    n_files = 0
    for item in sorted(directory.rglob("*")):
        if not item.is_file():
            continue
        n_files += 1
        relative = item.relative_to(directory).as_posix()
        try:
            text = item.read_text(encoding="utf-8", errors="replace")
        except OSError:
            findings.append(
                {"artifact": relative, "pattern_id": "unreadable_file", "count": 1}
            )
            continue
        for finding in scan_text(text, sentinels=sentinels):
            findings.append({"artifact": relative, **finding})
    return {"n_files_scanned": n_files, "findings": findings, "clean": not findings}


def scan_payload(payload: Any, *, sentinels: Sequence[str] = ()) -> dict[str, Any]:
    """Scan a JSON-serialisable payload before it is persisted."""
    findings = scan_text(_json_text(payload), sentinels=sentinels)
    return {"findings": findings, "clean": not findings}


def _aggregate_findings(findings: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Reduce findings to pattern ids and counts; artifact names are dropped."""
    counts: dict[str, int] = {}
    for finding in findings:
        pattern_id = finding.get("pattern_id")
        if not isinstance(pattern_id, str) or not pattern_id:
            continue
        count = finding.get("count")
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            count = 1
        counts[pattern_id] = counts.get(pattern_id, 0) + count
    return [{"pattern_id": key, "count": counts[key]} for key in sorted(counts)]


def _safe_run_status(value: Any) -> str | None:
    return value if isinstance(value, str) and value in _RUN_STATUSES else None


def _safe_config_mode(value: Any) -> str | None:
    return value if isinstance(value, str) and value in _CONFIG_MODES else None


def _sanitized_marker_fields(
    *,
    findings: Sequence[Mapping[str, Any]],
    provider_calls: int,
    max_calls: Any,
    include_identifiers: bool = False,
    adapter_id: str | None = None,
    requested_model: str | None = None,
    experiment_id: str | None = None,
    config_mode: str | None = None,
    run_status: str | None = None,
) -> dict[str, Any]:
    """Build a marker record with fixed messages, safe identifiers and counts only."""
    return {
        "adapter_id": adapter_id if include_identifiers else None,
        "requested_model": requested_model if include_identifiers else None,
        "experiment_id": experiment_id if include_identifiers else None,
        "experiment_dir": None,
        "config_mode": config_mode if include_identifiers else None,
        "run_status": run_status if include_identifiers else None,
        "smoke_status": "failed",
        "smoke_passed": False,
        "artifacts_verified": False,
        "provider_calls": int(provider_calls),
        "max_calls": (
            max_calls
            if isinstance(max_calls, int) and not isinstance(max_calls, bool)
            else None
        ),
        "report_scan_clean": False,
        "report_scan_findings": _aggregate_findings(findings),
        "sanitized": True,
    }


def _sanitized_failure_report(
    *,
    findings: Sequence[Mapping[str, Any]],
    provider_calls: int,
    max_calls: int,
    include_identifiers: bool = False,
    adapter_id: str | None = None,
    requested_model: str | None = None,
    experiment_id: str | None = None,
    config_mode: str | None = None,
    run_status: str | None = None,
) -> dict[str, Any]:
    """Build a replacement smoke report that holds no original payload text."""
    aggregated = _aggregate_findings(findings)
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "generated_at_utc": _utc_now(),
        "sanitized_failure": True,
        "adapter_id": adapter_id if include_identifiers else None,
        "experiment_id": experiment_id if include_identifiers else None,
        "experiment_dir": None,
        "config_mode": config_mode if include_identifiers else None,
        "partial_reasons": [],
        "smoke_status": "failed",
        "all_checks_passed": False,
        "run_status": run_status if include_identifiers else None,
        "requested_model": requested_model if include_identifiers else None,
        "observed_models": [],
        "n_unsafe_observed_models": 0,
        "provider_calls": int(provider_calls),
        "max_calls": int(max_calls),
        "tokens": {
            "input_tokens": None,
            "output_tokens": None,
            "source": "withheld",
            "estimated": False,
            "covers_all_attempts": False,
            "n_cases_with_retry": None,
            "completeness_note": "Withheld: the original report failed the scan.",
        },
        "pricing": {
            "currency": None,
            "input_cost_per_1m_tokens": None,
            "output_cost_per_1m_tokens": None,
            "estimated_cost": None,
            "note": "Withheld: the original report failed the scan.",
        },
        "artifact_verification": {"ok": False, "withheld": True},
        "artifact_scan": {
            "n_files_scanned": 0,
            "findings": aggregated,
            "clean": False,
        },
        "report_scan": {"findings": aggregated, "clean": False},
        "checks": [
            {
                "check_id": "payload_safety",
                "passed": False,
                "detail": (
                    "The original report was withheld because the secret-safety "
                    "scan found unsafe content."
                ),
            }
        ],
        "failure_note": (
            "The original report was withheld. Only fixed messages, pattern ids "
            "and counts are recorded here."
        ),
    }


def _sanitized_failure_payloads(
    *,
    adapter_id: str,
    requested_model: str,
    experiment_id: str | None,
    config_mode: str,
    run_status: Any,
    provider_calls: int,
    max_calls: int,
    findings: Sequence[Mapping[str, Any]],
    sentinels: Sequence[str] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return a replacement report and marker record that pass the same scan.

    The first attempt keeps the validated identifiers. When those still fail the
    scan, a second attempt drops every identifier. If that also fails, nothing is
    written and the run is refused.
    """
    safe_status = _safe_run_status(run_status)
    safe_mode = _safe_config_mode(config_mode)
    for include in (True, False):
        report = _sanitized_failure_report(
            findings=findings,
            provider_calls=provider_calls,
            max_calls=max_calls,
            include_identifiers=include,
            adapter_id=adapter_id,
            requested_model=requested_model,
            experiment_id=experiment_id,
            config_mode=safe_mode,
            run_status=safe_status,
        )
        marker = _sanitized_marker_fields(
            findings=findings,
            provider_calls=provider_calls,
            max_calls=max_calls,
            include_identifiers=include,
            adapter_id=adapter_id,
            requested_model=requested_model,
            experiment_id=experiment_id,
            config_mode=safe_mode,
            run_status=safe_status,
        )
        if (
            scan_payload(report, sentinels=sentinels)["clean"]
            and scan_payload(marker, sentinels=sentinels)["clean"]
        ):
            return report, marker
    raise SmokeRefused(
        "the sanitized failure record also failed the secret-safety scan; "
        "nothing was written"
    )


# --------------------------------------------------------------------------- #
# Validation helpers
# --------------------------------------------------------------------------- #


def parse_dependency_edges(values: Sequence[str]) -> tuple[tuple[str, str], ...]:
    """Parse ``consumer=provider`` command-line pairs into dependency edges."""
    edges: list[tuple[str, str]] = []
    for raw in values:
        if not isinstance(raw, str) or "=" not in raw:
            raise SmokeRefused("--dependency-edge must use the form consumer=provider")
        consumer, provider = (part.strip() for part in raw.split("=", 1))
        if not consumer or not provider:
            raise SmokeRefused("--dependency-edge must use the form consumer=provider")
        if consumer == provider:
            raise SmokeRefused("--dependency-edge cannot be a self-dependency")
        if (consumer, provider) in edges:
            raise SmokeRefused("--dependency-edge must not repeat a pair")
        edges.append((consumer, provider))
    return tuple(edges)


def b3_mode(
    *, semantic_encoder: Any | None, dependency_edges: Sequence[tuple[str, str]]
) -> tuple[str, tuple[str, ...]]:
    """Return the B3 configuration label and every missing full-B3 input."""
    reasons: list[str] = []
    if semantic_encoder is None:
        reasons.append("no semantic encoder: retrieval is lexical-only")
    if not dependency_edges:
        reasons.append("no dependency edges: dependency evidence is unavailable")
    return ("full" if not reasons else "partial_b3"), tuple(reasons)


def load_smoke_fixture(
    dataset_path: str | Path,
) -> tuple[RCADatasetFixture, tuple[IncidentCase, ...], bytes]:
    """Validate and return the exact source bytes for the runner's private copy.

    The approved path and digest are both required.
    """
    path = Path(dataset_path).resolve()
    if not path.is_file():
        raise SmokeRefused(f"smoke dataset does not exist: {path}")
    try:
        content = path.read_bytes()
        fixture = RCADatasetFixture.model_validate_json(content)
    except (ValueError, OSError) as exc:
        raise SmokeRefused(
            f"smoke dataset is not a valid RCA fixture ({type(exc).__name__})"
        ) from exc
    if not fixture.is_synthetic:
        raise SmokeRefused(
            "the smoke dataset must be marked is_synthetic=true; real incident logs "
            "must not be sent to a provider by this script"
        )
    if path != REVIEWED_FIXTURE_PATH.resolve():
        raise SmokeRefused(
            "a live smoke run may only use the reviewed synthetic fixture at "
            f"{REVIEWED_FIXTURE_PATH.as_posix()}; an is_synthetic flag alone "
            "does not prove that the log lines are safe to send to a provider"
        )
    if hashlib.sha256(content).hexdigest() != REVIEWED_FIXTURE_SHA256:
        raise SmokeRefused(
            "the reviewed synthetic smoke fixture has changed; review the new "
            "content and update REVIEWED_FIXTURE_SHA256 before a live run"
        )
    cases = tuple(case for case in fixture.cases if case.split == "smoke")
    if not cases:
        raise SmokeRefused("the smoke dataset must contain at least one split='smoke' case")
    if any(not case.candidate_services for case in cases):
        raise SmokeRefused("every smoke case must declare at least one candidate service")
    return fixture, cases, content


def validate_pricing_args(
    *,
    input_rate: float | None,
    output_rate: float | None,
    currency: str,
) -> tuple[float | None, float | None, str]:
    """Validate the pricing arguments; a zero price is valid, a negative one is not."""
    if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
        raise SmokeRefused("currency must be a three-letter uppercase code, e.g. USD")
    if (input_rate is None) != (output_rate is None):
        raise SmokeRefused("provide both token rates, or neither")
    if input_rate is None:
        return None, None, currency
    return (
        _require_finite_non_negative(input_rate, "input cost per 1M tokens"),
        _require_finite_non_negative(output_rate, "output cost per 1M tokens"),
        currency,
    )


def validate_call_budget(adapter_id: str, n_cases: int, max_calls: int) -> int:
    """Return the budget, or refuse when it cannot cover every smoke case."""
    limit = adapter_call_limit(adapter_id)
    budget = _require_positive_int(max_calls, "max_calls")
    if budget > limit:
        raise SmokeRefused(
            f"max_calls for {adapter_id} must not exceed its hard cap of {limit}"
        )
    needed = required_calls(adapter_id, n_cases)
    if budget < needed:
        raise SmokeRefused(
            f"{adapter_id} needs at least {needed} provider calls for {n_cases} "
            f"smoke cases; raise --max-calls (hard cap {limit})"
        )
    return budget


def require_api_key_present() -> None:
    """Refuse a live run when the key is absent; the value is never read."""
    if not os.getenv("OPENAI_API_KEY"):
        raise SmokeRefused(
            "OPENAI_API_KEY is not set; configure it in the shell environment "
            "before a live run"
        )


# --------------------------------------------------------------------------- #
# Preflight
# --------------------------------------------------------------------------- #


def build_preflight(
    *,
    adapter_id: str,
    dataset_path: str | Path,
    model: str | None,
    out_root: str | Path,
    with_encoder: bool,
    dependency_edges: Sequence[tuple[str, str]],
    max_calls: int,
    experiment_id: str | None = None,
    input_cost_per_1m_tokens: float | None = None,
    output_cost_per_1m_tokens: float | None = None,
    currency: str = "USD",
    allow_repeat: bool = False,
    max_output_tokens: int | None = None,
) -> dict[str, Any]:
    """Validate everything a live run needs, without a provider call or a write.

    ``configuration_valid`` reports whether the arguments are usable.
    ``live_run_ready`` additionally reports whether the environment and the repeat
    marker allow a live run now; ``blocking_reasons`` lists what is missing.
    """
    adapter = require_adapter_id(adapter_id)
    _, cases, _ = load_smoke_fixture(dataset_path)
    budget = validate_call_budget(adapter, len(cases), max_calls)
    output_tokens = validate_output_tokens(adapter, max_output_tokens)
    output_root, run_dir, report_path = _plan_outputs(out_root, experiment_id, adapter)
    label = require_model_label(model) if model is not None else None
    if adapter == "B2_semantic_only_llm" and not with_encoder:
        raise SmokeRefused(
            "B2_semantic_only_llm requires --with-encoder; a lexical-only index is "
            "not the semantic-only baseline"
        )
    if adapter == "B3_evidence_grounded_llm":
        mode, reasons = b3_mode(
            semantic_encoder=object() if with_encoder else None,
            dependency_edges=dependency_edges,
        )
    else:
        mode, reasons = "full", ()
    in_rate, out_rate, currency_code = validate_pricing_args(
        input_rate=input_cost_per_1m_tokens,
        output_rate=output_cost_per_1m_tokens,
        currency=currency,
    )

    marker = marker_path(output_root)
    lock = lock_path(output_root)
    blocking: list[str] = []
    completed = 0
    prior_attempts = 0
    stale = 0
    try:
        marker_data = load_marker(marker)
    except SmokeRefused:
        marker_data = None
        blocking.append("the smoke repeat marker is unreadable; fix or remove it")
    if marker_data is not None and label is not None:
        completed = completed_repeat_count(marker_data, adapter, label)
        prior_attempts = len(_attempts(marker_data, adapter, label))
        stale = len(stale_reservations(marker_data, adapter, label))
        if stale:
            blocking.append(
                "an unresolved attempt reservation exists; confirm that no run is "
                "active, then pass --recover-stale-attempt"
            )
        elif prior_attempts and not allow_repeat:
            blocking.append(
                "a previous provider attempt exists for this adapter and model; "
                "pass --allow-repeat"
            )
    if label is None:
        blocking.append("no --model supplied")
    if not os.getenv("OPENAI_API_KEY"):
        blocking.append("OPENAI_API_KEY is not set")
    lock_info = read_lock(lock)
    if lock_info["present"]:
        blocking.append(
            "a smoke lock file exists; another live run may be active"
            + (" (the lock is stale)" if lock_info["stale"] else "")
        )

    return {
        "adapter_id": adapter,
        "config_mode": mode,
        "partial_reasons": list(reasons),
        "dataset_path": str(Path(dataset_path).resolve()),
        "n_smoke_cases": len(cases),
        "candidate_services": {case.case_id: list(case.candidate_services) for case in cases},
        "requested_model": label,
        "with_encoder": bool(with_encoder),
        "dependency_edges": [list(edge) for edge in dependency_edges],
        "max_calls": budget,
        "hard_call_cap": adapter_call_limit(adapter),
        "required_calls": required_calls(adapter, len(cases)),
        "max_output_tokens": output_tokens,
        "max_output_tokens_cap": MAX_OUTPUT_TOKENS[adapter],
        "fixture_sha256": REVIEWED_FIXTURE_SHA256,
        "reviewed_fixture": True,
        "pricing": {
            "currency": currency_code,
            "input_cost_per_1m_tokens": in_rate,
            "output_cost_per_1m_tokens": out_rate,
            "estimated_cost": None,
            "note": "Preflight does not estimate cost; measured tokens do not exist yet.",
        },
        "experiment_id": run_dir.name,
        "experiment_dir": str(run_dir),
        "report_path": str(report_path),
        "openai_api_key_present": bool(os.getenv("OPENAI_API_KEY")),
        "out_root": str(output_root),
        "marker_path": str(marker),
        "lock_path": str(lock),
        "lock_present": bool(lock_info["present"]),
        "lock_stale": bool(lock_info["stale"]),
        "completed_repeats": completed,
        "prior_attempts": prior_attempts,
        "stale_reservations": stale,
        "configuration_valid": True,
        "live_run_ready": not blocking,
        "blocking_reasons": blocking,
        "provider_calls_made": 0,
        "note": (
            "Preflight only. No provider call was made, no experiment directory "
            "was created and no encoder was loaded."
        ),
    }


# --------------------------------------------------------------------------- #
# Client construction
# --------------------------------------------------------------------------- #


def build_client(
    *,
    model: str,
    timeout_seconds: float,
    max_output_tokens: int,
    llm_client: Any | None = None,
) -> Any:
    """Return a budget-ready client: injected, or a real one-attempt-per-call client.

    The SDK client is built here with ``max_retries=0`` and the setting is verified
    before use, so one ``complete()`` call is one SDK completion attempt. The API
    key is read from the environment and is never stored, logged or copied into
    artifacts.
    """
    if llm_client is not None:
        return llm_client
    require_api_key_present()
    try:
        from openai import OpenAI
    except ImportError as exc:  # pragma: no cover - declared project dependency
        raise SmokeRefused(
            "the openai package is required for a live smoke run"
        ) from exc
    from src.llm.client import OpenAIChatClient

    sdk_client = OpenAI(
        api_key=os.environ["OPENAI_API_KEY"],
        timeout=timeout_seconds,
        max_retries=0,
    )
    if getattr(sdk_client, "max_retries", None) != 0:
        close = getattr(sdk_client, "close", None)
        if callable(close):
            try:
                close()
            except Exception:  # pragma: no cover - defensive cleanup
                pass
        raise SmokeRefused(
            "the OpenAI SDK client did not accept max_retries=0; refusing to run "
            "with automatic SDK retries enabled"
        )
    return OpenAIChatClient(
        model=model,
        timeout_seconds=timeout_seconds,
        max_output_tokens=max_output_tokens,
        client=sdk_client,
    )


# --------------------------------------------------------------------------- #
# Analysis
# --------------------------------------------------------------------------- #


def _check(check_id: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"check_id": check_id, "passed": bool(passed), "detail": detail}


def _prediction_records(out_dir: Path) -> list[dict[str, Any]]:
    path = out_dir / "predictions.jsonl"
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise SmokeRefused("predictions.jsonl contains a non-object record")
        records.append(value)
    return records


def _pricing(
    *,
    input_rate: float | None,
    output_rate: float | None,
    currency: str,
    input_tokens: int | None,
    output_tokens: int | None,
    usage_complete: bool = True,
) -> dict[str, Any]:
    """Estimate cost from measured tokens only; unknown cost stays unknown."""
    if input_rate is None:
        return {
            "currency": currency,
            "input_cost_per_1m_tokens": None,
            "output_cost_per_1m_tokens": None,
            "estimated_cost": None,
            "note": "No token rates supplied; cost is unknown, not zero.",
        }
    if input_tokens is None or output_tokens is None:
        return {
            "currency": currency,
            "input_cost_per_1m_tokens": input_rate,
            "output_cost_per_1m_tokens": output_rate,
            "estimated_cost": None,
            "note": "Measured token counts are incomplete; cost is unknown, not zero.",
        }
    if not usage_complete:
        return {
            "currency": currency,
            "input_cost_per_1m_tokens": input_rate,
            "output_cost_per_1m_tokens": output_rate,
            "estimated_cost": None,
            "note": (
                "Token usage does not cover every SDK completion attempt, so a "
                "complete run cost is not claimed."
            ),
        }
    return {
        "currency": currency,
        "input_cost_per_1m_tokens": input_rate,
        "output_cost_per_1m_tokens": output_rate,
        "estimated_cost": (input_tokens * input_rate + output_tokens * output_rate)
        / 1_000_000,
        "note": "Estimated from measured provider-reported tokens and supplied rates.",
    }


def analyze_run(
    *,
    adapter_id: str,
    out_dir: str | Path,
    fixture: Any,
    manifest: Mapping[str, Any],
    scan: Mapping[str, Any],
    artifact_verification: Mapping[str, Any],
    requested_model: str,
    config_mode: str,
    partial_reasons: Sequence[str],
    input_rate: float | None,
    output_rate: float | None,
    currency: str,
    calls: int,
    max_calls: int,
) -> dict[str, Any]:
    """Build the smoke report: named checks plus measured telemetry."""
    directory = Path(out_dir)
    predictions = _prediction_records(directory)
    cases_by_id = {case.case_id: case for case in fixture.cases}
    run_status = manifest.get("status")
    checks: list[dict[str, Any]] = []

    checks.append(
        _check(
            "fixture_is_synthetic",
            bool(fixture.is_synthetic),
            "the smoke fixture is marked is_synthetic=true",
        )
    )
    checks.append(
        _check(
            "run_completed",
            run_status == "completed",
            f"experiment status is {run_status!r}",
        )
    )
    checks.append(
        _check(
            "all_cases_ok",
            bool(predictions) and all(item.get("status") == "ok" for item in predictions),
            "every case must finish with status 'ok'",
        )
    )

    token_issues: list[str] = []
    input_total = 0
    output_total = 0
    input_complete = bool(predictions)
    output_complete = bool(predictions)
    for index, item in enumerate(predictions):
        usage = item.get("token_usage")
        if not isinstance(usage, Mapping):
            token_issues.append(f"case {index}: token usage missing")
            input_complete = False
            output_complete = False
            continue
        if usage.get("is_estimated") is not False:
            token_issues.append(f"case {index}: token usage is not measured")
        for field in ("input_tokens", "output_tokens"):
            value = usage.get(field)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                token_issues.append(f"case {index}: {field} missing")
                if field == "input_tokens":
                    input_complete = False
                else:
                    output_complete = False
            elif field == "input_tokens":
                input_total += value
            else:
                output_total += value
    checks.append(
        _check(
            "token_usage_measured",
            not token_issues,
            "; ".join(token_issues) or "provider-reported token counts are present",
        )
    )

    # B3 sums provider-reported usage over every completion that returned, so a
    # retried case is covered only when each attempt returned a completion. An
    # attempt that raised reports no usage and cannot be detected from the total,
    # so a retried case is never claimed as complete.
    retry_counts: list[int] = []
    for item in predictions:
        raw = item.get("raw_output")
        generation = raw.get("generation") if isinstance(raw, Mapping) else None
        attempts = generation.get("attempts") if isinstance(generation, Mapping) else None
        if isinstance(attempts, int) and not isinstance(attempts, bool):
            retry_counts.append(attempts)
    n_cases_with_retry = sum(1 for value in retry_counts if value > 1)
    usage_complete = (
        input_complete and output_complete and not token_issues and not n_cases_with_retry
    )
    if n_cases_with_retry:
        completeness_note = (
            "Provider-reported usage is summed over completions that returned. "
            "A failed attempt can lack usage, so a retried case is not claimed as complete."
        )
    elif usage_complete:
        completeness_note = "One completion per case; the totals cover every attempt."
    else:
        completeness_note = "Measured token counts are incomplete."
    checks.append(
        _check(
            "latency_recorded",
            bool(predictions)
            and all(isinstance(item.get("latency_ms"), (int, float)) for item in predictions),
            "every prediction must record latency_ms",
        )
    )

    recorded_model = (
        manifest.get("config", {}).get("extra_params", {}).get("requested_model")
        if isinstance(manifest.get("config"), Mapping)
        else None
    )
    checks.append(
        _check(
            "requested_model_recorded",
            recorded_model == requested_model,
            "the requested model is recorded in config.extra_params",
        )
    )

    observed_raw = [(item.get("raw_output") or {}).get("model") for item in predictions]
    safe_observed = sorted(
        {
            value
            for value in observed_raw
            if isinstance(value, str) and _bounded_identifier_label(value) == value
        }
    )
    n_unsafe_observed = sum(
        1
        for value in observed_raw
        if not (isinstance(value, str) and _bounded_identifier_label(value) == value)
    )
    checks.append(
        _check(
            "observed_model_label_safe",
            bool(observed_raw) and n_unsafe_observed == 0,
            "every case must record an allowlisted provider-echoed model label",
        )
    )

    if adapter_id != "B3_evidence_grounded_llm":
        ranking_ok = bool(predictions) and all(
            bool(item.get("ranked_services")) for item in predictions
        )
        checks.append(
            _check(
                "ranking_non_empty",
                ranking_ok,
                "every case must return at least one ranked service",
            )
        )
        subset_issues = []
        for index, item in enumerate(predictions):
            case = cases_by_id.get(item.get("case_id"))
            allowed = set(case.candidate_services) if case is not None else set()
            unknown = sorted(set(item.get("ranked_services") or []) - allowed)
            if case is None or unknown:
                subset_issues.append(f"case {index}: {len(unknown)} unknown service(s)")
        checks.append(
            _check(
                "ranking_within_candidates",
                not subset_issues,
                "; ".join(subset_issues) or "every ranked service is a candidate service",
            )
        )
    else:
        checks.append(
            _check(
                "b3_full_configuration",
                config_mode == "full",
                "full B3 needs a semantic encoder and dependency edges"
                if config_mode != "full"
                else "semantic encoder and dependency edges are configured",
            )
        )
        invoked = [
            bool(((item.get("raw_output") or {}).get("generation") or {}).get("llm_invoked"))
            for item in predictions
        ]
        checks.append(
            _check(
                "b3_llm_invoked",
                bool(invoked) and all(invoked),
                "hypothesis generation must call the model for every case",
            )
        )
        evidence_counts = [
            ((item.get("raw_output") or {}).get("evidence") or {}).get(
                "n_evidence_items"
            )
            for item in predictions
        ]
        checks.append(
            _check(
                "b3_evidence_present",
                bool(evidence_counts)
                and all(isinstance(count, int) and count > 0 for count in evidence_counts),
                "the evidence package must contain at least one evidence item per case",
            )
        )

        verification_ok = []
        grounding_ok = []
        services_ok = []
        for item in predictions:
            raw = item.get("raw_output") or {}
            verification = raw.get("verification") or {}
            summary = verification.get("summary") or {}
            supported = summary.get("supported", 0)
            partially = summary.get("partially_supported", 0)
            verification_ok.append(
                verification.get("status") in _VERIFIED_STATUSES
                and isinstance(supported, int)
                and isinstance(partially, int)
                and supported + partially > 0
            )
            ranking = raw.get("ranking") or {}
            evidence = raw.get("evidence") or {}
            allowed_ids = set(evidence.get("candidate_event_ids") or [])
            ranked = ranking.get("ranked") or []
            grounded = (
                ranking.get("status") == "ranked"
                and bool(ranked)
                and all(
                    isinstance(entry, Mapping)
                    and entry.get("eligible_for_recommendation") is True
                    and entry.get("verification_status")
                    in _SUPPORTED_HYPOTHESIS_STATUSES
                    and entry.get("candidate_event_id") in allowed_ids
                    for entry in ranked
                )
            )
            grounding_ok.append(bool(grounded))
            eligible_services = {
                entry.get("service")
                for entry in ranked
                if isinstance(entry, Mapping)
                and entry.get("eligible_for_recommendation") is True
            }
            services_ok.append(
                bool(item.get("ranked_services"))
                and set(item.get("ranked_services") or []) <= eligible_services
            )
        checks.append(
            _check(
                "b3_verification_grounded",
                bool(verification_ok) and all(verification_ok),
                "each case needs verified or partially verified hypotheses",
            )
        )
        checks.append(
            _check(
                "b3_ranking_grounded",
                bool(grounding_ok) and all(grounding_ok),
                "ranked entries must be eligible, verified and present in the evidence package",
            )
        )
        checks.append(
            _check(
                "b3_ranked_services_grounded",
                bool(services_ok) and all(services_ok),
                "every returned service must come from an eligible ranked hypothesis",
            )
        )

    checks.append(
        _check(
            "artifacts_verified",
            bool(artifact_verification.get("ok"))
            and int(artifact_verification.get("n_hash_failures", 1)) == 0
            and int(artifact_verification.get("n_hashes_checked", 0)) > 0,
            "manifest checksums must verify for every artifact",
        )
    )
    checks.append(
        _check(
            "artifact_scan_clean",
            bool(scan.get("clean")),
            "no credential-shaped string, provider URL or sentinel in artifacts",
        )
    )

    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "generated_at_utc": _utc_now(),
        "adapter_id": adapter_id,
        "experiment_id": manifest.get("experiment_id"),
        "experiment_dir": str(directory),
        "config_mode": config_mode,
        "partial_reasons": list(partial_reasons),
        "config_mode_note": (
            "This run is a partial B3 configuration and must not be reported as full B3."
            if config_mode == "partial_b3"
            else "Configured inputs for this adapter id are present."
        ),
        "smoke_status": "failed",
        "all_checks_passed": False,
        "run_status": run_status,
        "requested_model": requested_model,
        "observed_models": safe_observed,
        "n_unsafe_observed_models": n_unsafe_observed,
        "model_identity_note": (
            "requested_model is the operator-supplied label; observed_models are the "
            "provider-echoed labels that passed the allowlist. They are recorded "
            "separately, and an unsafe label is counted, never persisted."
        ),
        "provider_calls": calls,
        "max_calls": max_calls,
        "budget_note": (
            "provider_calls counts bounded SDK completion attempts. Automatic SDK "
            "retries are disabled, so wire-level HTTP attempts were not measured."
        ),
        "tokens": {
            "input_tokens": input_total if input_complete else None,
            "output_tokens": output_total if output_complete else None,
            "source": "provider_reported",
            "estimated": False,
            "covers_all_attempts": usage_complete,
            "n_cases_with_retry": n_cases_with_retry,
            "completeness_note": completeness_note,
        },
        "pricing": _pricing(
            input_rate=input_rate,
            output_rate=output_rate,
            currency=currency,
            input_tokens=input_total if input_complete else None,
            output_tokens=output_total if output_complete else None,
            usage_complete=usage_complete,
        ),
        "artifact_verification": dict(artifact_verification),
        "artifact_scan": dict(scan),
        "checks": checks,
    }
    finalize_report_status(report)
    return report


def finalize_report_status(report: dict[str, Any]) -> None:
    """Recompute ``all_checks_passed`` and ``smoke_status`` from the check list."""
    all_passed = all(item["passed"] for item in report["checks"])
    report["all_checks_passed"] = all_passed
    if all_passed:
        report["smoke_status"] = "passed"
    elif report.get("config_mode") == "partial_b3":
        report["smoke_status"] = "partial"
    else:
        report["smoke_status"] = "failed"


def _write_report(path: Path, text: str) -> None:
    """Recheck the destination and write the already scanned report text."""
    if _unused_output(path.parent, path.name) != path:
        raise SmokeRefused("the smoke report path changed during the run")
    _write_text_atomic(path, text)


# --------------------------------------------------------------------------- #
# Live run
# --------------------------------------------------------------------------- #


def run_smoke(
    *,
    adapter_id: str,
    model: str,
    allow_live_api: bool,
    dataset_path: str | Path = DEFAULT_DATASET,
    out_root: str | Path = DEFAULT_OUT_ROOT,
    allow_repeat: bool = False,
    recover_stale_attempt: bool = False,
    with_encoder: bool = False,
    dependency_edges: Sequence[tuple[str, str]] = (),
    max_calls: int | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_output_tokens: int | None = None,
    input_cost_per_1m_tokens: float | None = None,
    output_cost_per_1m_tokens: float | None = None,
    currency: str = "USD",
    experiment_id: str | None = None,
    llm_client: Any | None = None,
    semantic_encoder: Any | None = None,
    sentinels: Sequence[str] = (),
    lock_stale_seconds: float = LOCK_STALE_SECONDS,
    reservation_stale_seconds: float = RESERVATION_STALE_SECONDS,
) -> dict[str, Any]:
    """Run one adapter smoke test, verify its artifacts and record the attempt.

    ``llm_client`` and ``semantic_encoder`` exist for offline tests. A caller that
    supplies ``llm_client`` skips the environment-key requirement and the SDK
    client, but every budget, repeat, artifact and grounding check still runs.

    Every argument, the key presence, the call budget and the repeat marker are
    validated before the encoder is loaded and before the first provider call.
    """
    if not allow_live_api:
        raise SmokeRefused(
            "a live provider run needs --allow-live-api; preflight only makes no call"
        )
    adapter = require_adapter_id(adapter_id)
    label = require_model_label(model)
    limit = adapter_call_limit(adapter)
    timeout = _require_finite_positive(timeout_seconds, "timeout_seconds")
    output_tokens = validate_output_tokens(adapter, max_output_tokens)
    fixture_path = Path(dataset_path).resolve()
    fixture, smoke_cases, fixture_bytes = load_smoke_fixture(fixture_path)
    budget = validate_call_budget(
        adapter, len(smoke_cases), max_calls if max_calls is not None else limit
    )
    output_root, run_dir, report_path = _plan_outputs(out_root, experiment_id, adapter)
    experiment_id = run_dir.name

    if adapter == "B2_semantic_only_llm" and semantic_encoder is None and not with_encoder:
        raise SmokeRefused(
            "B2_semantic_only_llm requires a semantic encoder; pass --with-encoder"
        )
    if adapter == "B3_evidence_grounded_llm":
        mode, reasons = b3_mode(
            semantic_encoder=(
                semantic_encoder
                if semantic_encoder is not None
                else (object() if with_encoder else None)
            ),
            dependency_edges=dependency_edges,
        )
    else:
        mode, reasons = "full", ()

    # Validate pricing inputs before any provider call, so a bad cost argument
    # cannot be discovered after the requests have already been billed.
    in_rate, out_rate, currency_code = validate_pricing_args(
        input_rate=input_cost_per_1m_tokens,
        output_rate=output_cost_per_1m_tokens,
        currency=currency,
    )

    marker = marker_path(output_root)

    with (
        smoke_lock(
            output_root,
            stale_after=lock_stale_seconds,
        ),
        tempfile.TemporaryDirectory(prefix="task5-fixture-") as snapshot_dir,
    ):
        # The lock serializes cooperating runs. Recheck after acquiring it.
        _plan_outputs(output_root, experiment_id, adapter)
        if recover_stale_attempt:
            recover_stale_reservations(
                marker,
                adapter,
                label,
                stale_after=reservation_stale_seconds,
                sentinels=sentinels,
            )
        guard_repeat(
            load_marker(marker),
            adapter,
            label,
            allow_repeat=allow_repeat,
            recover_stale_attempt=recover_stale_attempt,
            stale_after=reservation_stale_seconds,
        )

        # The key and the SDK client are validated before the encoder is loaded, so
        # a bad live configuration cannot trigger a model download.
        base_client = build_client(
            model=label,
            timeout_seconds=timeout,
            max_output_tokens=output_tokens,
            llm_client=llm_client,
        )
        budgeted = BudgetedLLMClient(base_client, max_calls=budget)

        if semantic_encoder is None and with_encoder:
            from src.retrieval.event_retriever import sentence_transformer_encoder

            semantic_encoder = sentence_transformer_encoder()

        snapshot_path = Path(snapshot_dir) / REVIEWED_FIXTURE_PATH.name
        snapshot_path.write_bytes(fixture_bytes)
        config = ExperimentConfig(
            experiment_name=f"llm_provider_smoke_{adapter}",
            run_kind="baseline",
            target_name=adapter,
            dataset_path=str(snapshot_path.resolve()),
            split="smoke",
            extra_params={
                "smoke_test": True,
                "provider": "openai",
                "requested_model": label,
                "max_calls": budget,
                "sdk_max_retries": 0,
                "config_mode": mode,
                "partial_reasons": list(reasons),
                "reviewed_fixture_sha256": REVIEWED_FIXTURE_SHA256,
            },
        )
        injection = LLMAdapterInjection(
            llm_client=budgeted,
            semantic_encoder=semantic_encoder,
            dependency_edges=tuple(dependency_edges),
        )

        reservation_id = reserve_attempt(
            marker,
            {
                "adapter_id": adapter,
                "requested_model": label,
                "experiment_id": experiment_id,
                "config_mode": mode,
                "max_calls": budget,
            },
            sentinels=sentinels,
        )

        calls = 0
        stage = "run"
        attempt_finalized = False
        report_written = False
        try:
            out_dir, manifest = run_rca_experiment(
                config,
                out_root=output_root,
                experiment_id=experiment_id,
                llm_injection=injection,
            )
            calls = budgeted.calls
            resolved_out = Path(out_dir).resolve()
            if resolved_out != run_dir or manifest.get("experiment_id") != experiment_id:
                raise SmokeRefused("the runner returned a different experiment directory or id")

            stage = "verification"
            artifact_verification = verify_experiment_dir(out_dir)
            stage = "scan"
            scan = scan_artifacts(out_dir, sentinels=sentinels)
            stage = "analysis"
            report = analyze_run(
                adapter_id=adapter,
                out_dir=out_dir,
                fixture=fixture,
                manifest=manifest,
                scan=scan,
                artifact_verification=artifact_verification,
                requested_model=label,
                config_mode=mode,
                partial_reasons=reasons,
                input_rate=in_rate,
                output_rate=out_rate,
                currency=currency_code,
                calls=calls,
                max_calls=budget,
            )

            report["fixture"] = {
                "path": str(fixture_path),
                "sha256": REVIEWED_FIXTURE_SHA256,
                "reviewed": True,
            }
            # Add the success fields before scanning. Both complete documents must
            # pass before either success claim can be persisted.
            report["report_scan"] = {"findings": [], "clean": True}
            report["checks"].append(
                _check(
                    "smoke_report_scan_clean",
                    True,
                    "the final smoke report and marker passed the secret-safety scan",
                )
            )
            finalize_report_status(report)
            marker_record = _marker_record_from_report(
                report,
                experiment=experiment_id,
                out_dir=out_dir,
                artifact_verification=artifact_verification,
                calls=calls,
                max_calls=budget,
            )

            def persist_report() -> None:
                nonlocal report_written, stage
                _write_report(report_path, report_text)
                report_written = True
                stage = "marker_write"

            try:
                stage = "report_scan"
                report_text = _checked_json(report, sentinels=sentinels)
                stage = "report_write"
                finalize_attempt(
                    marker,
                    reservation_id,
                    status="completed",
                    sentinels=sentinels,
                    before_write=persist_report,
                    **marker_record,
                )
            except UnsafePayload as exc:
                stage = "report_scan"
                sanitized_report, sanitized_marker = _sanitized_failure_payloads(
                    adapter_id=adapter,
                    requested_model=label,
                    experiment_id=experiment_id,
                    config_mode=mode,
                    run_status=report.get("run_status"),
                    provider_calls=calls,
                    max_calls=budget,
                    findings=exc.findings,
                    sentinels=sentinels,
                )
                report_text = _checked_json(sanitized_report, sentinels=sentinels)
                finalize_attempt(
                    marker,
                    reservation_id,
                    status="failed" if calls else "no_calls",
                    error_category="report_scan",
                    sentinels=sentinels,
                    before_write=persist_report,
                    **sanitized_marker,
                )
                attempt_finalized = True
                raise SmokeRefused(
                    "the smoke report or the attempt marker record failed the "
                    "secret-safety scan; the original payload was withheld and a "
                    "sanitized failure record was written"
                )
            attempt_finalized = True
        except BaseException as exc:
            if not attempt_finalized:
                if report_written:
                    # A report write can succeed just before the marker write fails.
                    try:
                        report_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                calls = budgeted.calls
                try:
                    finalize_attempt(
                        marker,
                        reservation_id,
                        status="failed" if calls else "no_calls",
                        error_category=stage,
                        provider_calls=calls,
                        max_calls=budget,
                        error_type=type(exc).__name__,
                        sentinels=sentinels,
                    )
                except BaseException:
                    # Keep the reservation when no safe final marker can be written.
                    # A secondary failure must not hide the original exception.
                    pass
            raise

    return report


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Preflight or run one real-provider smoke test for a Member 4 LLM "
            "adapter. Preflight is the default and makes no provider call."
        )
    )
    parser.add_argument("--adapter", required=True, help="LLM adapter id to smoke test")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET,
        help=f"synthetic smoke fixture (default: {DEFAULT_DATASET.as_posix()})",
    )
    parser.add_argument("--model", default=None, help="explicit provider model id")
    parser.add_argument(
        "--out-root",
        type=Path,
        default=DEFAULT_OUT_ROOT,
        help=f"parent directory for smoke runs (default: {DEFAULT_OUT_ROOT.as_posix()})",
    )
    parser.add_argument(
        "--max-calls",
        type=int,
        default=None,
        help="hard per-invocation provider-call budget (default: the adapter cap)",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"per-request timeout (default: {DEFAULT_TIMEOUT_SECONDS})",
    )
    parser.add_argument(
        "--max-output-tokens",
        type=int,
        default=None,
        help="per-request output token ceiling (default: the adapter default)",
    )
    parser.add_argument(
        "--with-encoder",
        action="store_true",
        help="load the local SentenceTransformer encoder (may download model files)",
    )
    parser.add_argument(
        "--dependency-edge",
        action="append",
        default=[],
        metavar="CONSUMER=PROVIDER",
        help="static dependency edge for B3 (repeatable)",
    )
    parser.add_argument(
        "--input-cost-per-1m-tokens",
        type=float,
        default=None,
        help="current input price per 1M tokens; omit to leave cost unknown",
    )
    parser.add_argument(
        "--output-cost-per-1m-tokens",
        type=float,
        default=None,
        help="current output price per 1M tokens; omit to leave cost unknown",
    )
    parser.add_argument("--currency", default="USD", help="three-letter currency code")
    parser.add_argument(
        "--experiment-id", default=None, help="explicit experiment directory name"
    )
    parser.add_argument(
        "--allow-live-api",
        action="store_true",
        help="make real provider calls (requires --model and OPENAI_API_KEY)",
    )
    parser.add_argument(
        "--allow-repeat",
        action="store_true",
        help="allow a repeated provider run for the same adapter and model",
    )
    parser.add_argument(
        "--recover-stale-attempt",
        action="store_true",
        help=(
            "release an unresolved attempt reservation older than the stale "
            "threshold; confirm first that no smoke run is active"
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv

        load_dotenv(override=False)
    except ImportError:  # pragma: no cover - python-dotenv is a declared dependency
        pass

    try:
        edges = parse_dependency_edges(args.dependency_edge)
        preflight = build_preflight(
            adapter_id=args.adapter,
            dataset_path=args.dataset,
            model=args.model,
            out_root=args.out_root,
            with_encoder=args.with_encoder,
            dependency_edges=edges,
            max_calls=(
                args.max_calls
                if args.max_calls is not None
                else adapter_call_limit(args.adapter)
            ),
            experiment_id=args.experiment_id,
            input_cost_per_1m_tokens=args.input_cost_per_1m_tokens,
            output_cost_per_1m_tokens=args.output_cost_per_1m_tokens,
            currency=args.currency,
            allow_repeat=args.allow_repeat,
            max_output_tokens=args.max_output_tokens,
        )
        if not args.allow_live_api:
            print(json.dumps(preflight, indent=2, sort_keys=True))
            print(
                "\nPREFLIGHT ONLY: no provider call was made, no run directory was "
                "created and no encoder was loaded. Add --allow-live-api to run the "
                "smoke test.",
                file=sys.stderr,
            )
            return 0

        if not args.model:
            raise SmokeRefused("a live provider run needs an explicit --model")
        report = run_smoke(
            adapter_id=args.adapter,
            model=args.model,
            allow_live_api=True,
            dataset_path=args.dataset,
            out_root=args.out_root,
            allow_repeat=args.allow_repeat,
            recover_stale_attempt=args.recover_stale_attempt,
            with_encoder=args.with_encoder,
            dependency_edges=edges,
            max_calls=args.max_calls,
            timeout_seconds=args.timeout_seconds,
            max_output_tokens=args.max_output_tokens,
            input_cost_per_1m_tokens=args.input_cost_per_1m_tokens,
            output_cost_per_1m_tokens=args.output_cost_per_1m_tokens,
            currency=args.currency,
            experiment_id=preflight["experiment_id"],
        )
    except SmokeRefused as exc:
        print(f"SMOKE RUN REFUSED: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, FileExistsError) as exc:
        print(f"SMOKE RUN FAILED: {type(exc).__name__}", file=sys.stderr)
        return 2

    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["smoke_status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
