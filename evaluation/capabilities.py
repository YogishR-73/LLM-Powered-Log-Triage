"""Capability detection for Member 3 core APIs and Member 4 evaluation adapters.

Replaces brittle file-existence checks with public API verification across
``src/llm``, ``src/retrieval``, ``src/verification``, ``src/rca``, and
``src/pipeline``, while tracking four distinct readiness states for each
evaluation baseline or ablation:

1. ``core_components_exist`` — Member 3 public APIs are importable.
2. ``adapter_exists`` — Member 4 evaluation adapter is implemented.
3. ``smoke_tested`` — Adapter has passed offline fake-client smoke tests.
4. ``benchmark_evaluated`` — Adapter has completed a benchmark evaluation.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal


@dataclass(frozen=True)
class CoreAPISpec:
    """Public API contract required from a Member 3 module."""

    component_name: str
    module_path: str
    required_dir: str
    required_symbols: tuple[str, ...]


CORE_API_SPECS: dict[str, CoreAPISpec] = {
    "llm": CoreAPISpec(
        component_name="llm",
        module_path="src.llm",
        required_dir="src/llm",
        required_symbols=(
            "LLMClient",
            "LLMCompletion",
            "LLMUsage",
            "OpenAIChatClient",
            "HypothesisGenerator",
            "HypothesisResponse",
            "RootCauseHypothesis",
            "build_bounded_evidence_context",
            "build_hypothesis_messages",
        ),
    ),
    "retrieval": CoreAPISpec(
        component_name="retrieval",
        module_path="src.retrieval",
        required_dir="src/retrieval",
        required_symbols=(
            "HybridEventRetriever",
            "ServiceDependencyIndex",
            "retrieve_dependency_context",
            "RetrievalHit",
        ),
    ),
    "verification": CoreAPISpec(
        component_name="verification",
        module_path="src.verification",
        required_dir="src/verification",
        required_symbols=(
            "EvidenceVerifier",
            "EvidenceVerificationReport",
            "verify_hypotheses",
        ),
    ),
    "rca": CoreAPISpec(
        component_name="rca",
        module_path="src.rca",
        required_dir="src/rca",
        required_symbols=(
            "rank_hypotheses",
            "RCARankingResult",
            "RankedHypothesis",
            "RankingWeights",
        ),
    ),
    "pipeline": CoreAPISpec(
        component_name="pipeline",
        module_path="src.pipeline",
        required_dir="src/pipeline",
        required_symbols=(
            "run_incident_pipeline",
            "IncidentPlan",
            "IncidentPipelineError",
        ),
    ),
}


@dataclass(frozen=True)
class CoreComponentStatus:
    """Verification result for one Member 3 core component."""

    component_name: str
    module_path: str
    available: bool
    checked_symbols: tuple[str, ...]
    missing_symbols: tuple[str, ...]
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "component_name": self.component_name,
            "module_path": self.module_path,
            "available": self.available,
            "checked_symbols": list(self.checked_symbols),
            "missing_symbols": list(self.missing_symbols),
            "error": self.error,
        }


@dataclass(frozen=True)
class CapabilitySpec:
    """Static definition of an LLM baseline or ablation capability."""

    capability_id: str
    kind: Literal["baseline", "ablation"]
    display_name: str
    required_components: tuple[str, ...]
    required_modules: tuple[str, ...]


LLM_CAPABILITY_SPECS: tuple[CapabilitySpec, ...] = (
    CapabilitySpec(
        capability_id="B1_direct_llm",
        kind="baseline",
        display_name="Baseline B1 — Direct LLM",
        required_components=("llm", "pipeline"),
        required_modules=(
            "src/llm/client.py",
            "src/llm/hypothesis_generation.py",
            "src/llm/schemas.py",
            "src/pipeline/incident_runner.py",
        ),
    ),
    CapabilitySpec(
        capability_id="B2_semantic_only_llm",
        kind="baseline",
        display_name="Baseline B2 — Semantic-Only LLM",
        required_components=("llm", "retrieval", "pipeline"),
        required_modules=(
            "src/llm/client.py",
            "src/llm/hypothesis_generation.py",
            "src/llm/schemas.py",
            "src/retrieval/event_retriever.py",
            "src/pipeline/incident_runner.py",
        ),
    ),
    CapabilitySpec(
        capability_id="B3_evidence_grounded_llm",
        kind="baseline",
        display_name="Baseline B3 — Evidence-Grounded LLM",
        required_components=("llm", "retrieval", "verification", "rca", "pipeline"),
        required_modules=(
            "src/llm/client.py",
            "src/llm/hypothesis_generation.py",
            "src/llm/schemas.py",
            "src/retrieval/event_retriever.py",
            "src/retrieval/dependency_expansion.py",
            "src/verification/evidence_verifier.py",
            "src/rca/ranking.py",
            "src/pipeline/incident_runner.py",
        ),
    ),
    CapabilitySpec(
        capability_id="llm_ablate_no_semantic",
        kind="ablation",
        display_name="LLM Ablation — No Semantic Retrieval",
        required_components=("llm", "retrieval", "pipeline"),
        required_modules=(
            "src/llm/hypothesis_generation.py",
            "src/retrieval/event_retriever.py",
            "src/pipeline/incident_runner.py",
        ),
    ),
    CapabilitySpec(
        capability_id="llm_ablate_no_temporal",
        kind="ablation",
        display_name="LLM Ablation — No Temporal Graph",
        required_components=("llm", "pipeline"),
        required_modules=(
            "src/llm/hypothesis_generation.py",
            "src/pipeline/incident_runner.py",
        ),
    ),
    CapabilitySpec(
        capability_id="llm_ablate_no_dependency",
        kind="ablation",
        display_name="LLM Ablation — No Dependency Graph",
        required_components=("llm", "retrieval", "pipeline"),
        required_modules=(
            "src/retrieval/dependency_expansion.py",
            "src/pipeline/incident_runner.py",
        ),
    ),
    CapabilitySpec(
        capability_id="llm_ablate_no_verification",
        kind="ablation",
        display_name="LLM Ablation — No Evidence Verification",
        required_components=("llm", "verification", "rca", "pipeline"),
        required_modules=(
            "src/verification/evidence_verifier.py",
            "src/rca/ranking.py",
            "src/pipeline/incident_runner.py",
        ),
    ),
)

# Registry of Member 4 LLM adapters that are actually implemented and reachable
# through the experiment runner's explicit dependency-injection path. Adapter
# existence is the weakest claim: it says nothing about smoke or benchmark status.
IMPLEMENTED_LLM_ADAPTERS: frozenset[str] = frozenset(
    {
        "B1_direct_llm",
        "B2_semantic_only_llm",
        "B3_evidence_grounded_llm",
    }
)
# Intentionally empty: no adapter has been smoke-tested or benchmark-evaluated.
# Only offline fake-client tests exist, which is not smoke-test evidence.
SMOKE_TESTED_LLM_ADAPTERS: frozenset[str] = frozenset()
BENCHMARK_EVALUATED_LLM_ADAPTERS: frozenset[str] = frozenset()


@dataclass(frozen=True)
class CapabilityState:
    """Four-stage readiness state for one LLM baseline or ablation."""

    capability_id: str
    kind: Literal["baseline", "ablation"]
    display_name: str
    required_components: tuple[str, ...]
    required_modules: tuple[str, ...]
    core_components_exist: bool
    missing_components: tuple[str, ...]
    adapter_exists: bool
    smoke_tested: bool
    benchmark_evaluated: bool
    status: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "capability_id": self.capability_id,
            "kind": self.kind,
            "display_name": self.display_name,
            "required_components": list(self.required_components),
            "required_modules": list(self.required_modules),
            "core_components_exist": self.core_components_exist,
            "missing_components": list(self.missing_components),
            "adapter_exists": self.adapter_exists,
            "smoke_tested": self.smoke_tested,
            "benchmark_evaluated": self.benchmark_evaluated,
            "status": self.status,
        }


@dataclass(frozen=True)
class CapabilityReport:
    """Aggregated capability report for Member 3 core APIs and Member 4 adapters."""

    core_components: dict[str, CoreComponentStatus]
    capabilities: tuple[CapabilityState, ...]
    core_components_exist: bool
    adapters_implemented: bool
    llm_available: bool
    missing_components: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "core_components_exist": self.core_components_exist,
            "adapters_implemented": self.adapters_implemented,
            "llm_available": self.llm_available,
            "missing_components": list(self.missing_components),
            "core_components": {k: v.to_dict() for k, v in self.core_components.items()},
            "capabilities": [c.to_dict() for c in self.capabilities],
        }


def inspect_core_apis(repo_root: str | Path | None = None) -> dict[str, CoreComponentStatus]:
    """Verify Member 3 public APIs via module import and symbol inspection."""
    root = Path(repo_root).resolve() if repo_root is not None else None
    results: dict[str, CoreComponentStatus] = {}

    for comp_name, spec in CORE_API_SPECS.items():
        if root is not None and not (root / spec.required_dir).is_dir():
            results[comp_name] = CoreComponentStatus(
                component_name=comp_name,
                module_path=spec.module_path,
                available=False,
                checked_symbols=spec.required_symbols,
                missing_symbols=spec.required_symbols,
                error=f"Directory not found under repo_root: {spec.required_dir}",
            )
            continue

        try:
            mod = importlib.import_module(spec.module_path)
        except Exception as exc:
            results[comp_name] = CoreComponentStatus(
                component_name=comp_name,
                module_path=spec.module_path,
                available=False,
                checked_symbols=spec.required_symbols,
                missing_symbols=spec.required_symbols,
                error=f"{type(exc).__name__}: {exc}",
            )
            continue

        missing = tuple(sym for sym in spec.required_symbols if not hasattr(mod, sym))
        results[comp_name] = CoreComponentStatus(
            component_name=comp_name,
            module_path=spec.module_path,
            available=len(missing) == 0,
            checked_symbols=spec.required_symbols,
            missing_symbols=missing,
            error=f"Missing public symbols: {', '.join(missing)}" if missing else None,
        )

    return results


def _derive_capability_status(
    *,
    core_components_exist: bool,
    adapter_exists: bool,
    smoke_tested: bool,
    benchmark_evaluated: bool,
) -> str:
    if not core_components_exist:
        return "blocked_missing_core"
    if not adapter_exists:
        return "pending_adapter"
    if not smoke_tested:
        return "adapter_untested"
    if not benchmark_evaluated:
        return "smoke_tested_only"
    return "benchmark_evaluated"


def inspect_capabilities(
    repo_root: str | Path | None = None,
    *,
    implemented_adapters: frozenset[str] | set[str] | None = None,
    smoke_tested_ids: frozenset[str] | set[str] | None = None,
    benchmark_evaluated_ids: frozenset[str] | set[str] | None = None,
) -> CapabilityReport:
    """Inspect core Member 3 APIs and Member 4 adapter readiness."""
    core_status = inspect_core_apis(repo_root)
    impl_set = IMPLEMENTED_LLM_ADAPTERS if implemented_adapters is None else frozenset(implemented_adapters)
    smoke_set = SMOKE_TESTED_LLM_ADAPTERS if smoke_tested_ids is None else frozenset(smoke_tested_ids)
    bench_set = (
        BENCHMARK_EVALUATED_LLM_ADAPTERS
        if benchmark_evaluated_ids is None
        else frozenset(benchmark_evaluated_ids)
    )

    states: list[CapabilityState] = []
    for spec in LLM_CAPABILITY_SPECS:
        missing_comps = tuple(
            comp for comp in spec.required_components if not core_status[comp].available
        )
        core_ok = len(missing_comps) == 0
        adapter_ok = spec.capability_id in impl_set
        smoke_ok = adapter_ok and (spec.capability_id in smoke_set)
        bench_ok = smoke_ok and (spec.capability_id in bench_set)
        status = _derive_capability_status(
            core_components_exist=core_ok,
            adapter_exists=adapter_ok,
            smoke_tested=smoke_ok,
            benchmark_evaluated=bench_ok,
        )
        states.append(
            CapabilityState(
                capability_id=spec.capability_id,
                kind=spec.kind,
                display_name=spec.display_name,
                required_components=spec.required_components,
                required_modules=spec.required_modules,
                core_components_exist=core_ok,
                missing_components=missing_comps,
                adapter_exists=adapter_ok,
                smoke_tested=smoke_ok,
                benchmark_evaluated=bench_ok,
                status=status,
            )
        )

    missing_all = tuple(name for name, st in core_status.items() if not st.available)
    all_core_ok = len(missing_all) == 0
    baseline_states = [s for s in states if s.kind == "baseline"]
    adapters_ok = all(s.adapter_exists for s in baseline_states)

    return CapabilityReport(
        core_components=core_status,
        capabilities=tuple(states),
        core_components_exist=all_core_ok,
        adapters_implemented=adapters_ok,
        llm_available=all_core_ok and adapters_ok,
        missing_components=missing_all,
    )
