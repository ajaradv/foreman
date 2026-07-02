"""ModelRouter - cost/latency/capability routing (phase 2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from foreman.domain.models import Role, Task
from foreman.models.protocol import ModelBackend, ModelRegistry


@dataclass
class RoutingPolicy:
    prefer_local_for_roles: set[Role] = field(
        default_factory=lambda: {Role.PLANNER, Role.QA, Role.RESEARCH}
    )
    max_cost_usd: float | None = None
    prefer_low_latency: bool = True


@dataclass
class RoutingDecision:
    model_name: str
    reason: str
    estimated_cost: float | None = None
    cached: bool = False


class ModelRouter:
    """Pick a ModelBackend per task from cost/latency/capability/context."""

    def __init__(
        self,
        registry: ModelRegistry,
        policy: RoutingPolicy | None = None,
        cache: dict[str, Any] | None = None,
    ) -> None:
        self.registry = registry
        self.policy = policy or RoutingPolicy()
        self._cache = cache if cache is not None else {}
        self.decisions: list[RoutingDecision] = []

    def route(self, task: Task, cache_key: str | None = None) -> RoutingDecision:
        if cache_key and cache_key in self._cache:
            decision = RoutingDecision(
                model_name=self._cache[cache_key],
                reason="cache hit",
                cached=True,
            )
            self.decisions.append(decision)
            return decision

        names = self.registry.list_names()
        if not names:
            raise RuntimeError("No models registered")

        if task.role in self.policy.prefer_local_for_roles and "ollama" in names:
            decision = RoutingDecision(
                model_name="ollama",
                reason=f"role {task.role.value} prefers local model",
                estimated_cost=0.0,
            )
        elif "stub" in names:
            decision = RoutingDecision(model_name="stub", reason="fallback stub")
        else:
            decision = RoutingDecision(model_name=names[0], reason="default first model")

        if cache_key:
            self._cache[cache_key] = decision.model_name
        self.decisions.append(decision)
        return decision

    def get_model(self, task: Task, cache_key: str | None = None) -> ModelBackend:
        decision = self.route(task, cache_key=cache_key)
        return self.registry.get(decision.model_name)
