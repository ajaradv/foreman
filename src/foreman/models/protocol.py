"""ModelBackend interface - separate from AgentBackend."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, AsyncIterator, Protocol, runtime_checkable


@dataclass
class ModelMessage:
    role: str
    content: str


@dataclass
class ModelResponse:
    content: str
    tokens: int | None = None
    cost_usd: float | None = None


@runtime_checkable
class ModelBackend(Protocol):
    name: str

    async def chat(self, messages: list[ModelMessage]) -> ModelResponse:
        ...

    async def generate(self, prompt: str) -> ModelResponse:
        ...

    async def stream(self, messages: list[ModelMessage]) -> AsyncIterator[str]:
        ...


class ModelRegistry:
    def __init__(self) -> None:
        self._models: dict[str, ModelBackend] = {}

    def register(self, model: ModelBackend) -> None:
        self._models[model.name] = model

    def get(self, name: str) -> ModelBackend:
        if name not in self._models:
            raise KeyError(f"No model registered: {name}")
        return self._models[name]

    def list_names(self) -> list[str]:
        return list(self._models.keys())


class StubModelBackend:
    """Thin stub for phase 1 - used by tests and LocalLLM scaffolding."""

    name = "stub"

    async def chat(self, messages: list[ModelMessage]) -> ModelResponse:
        return ModelResponse(content="stub response", tokens=0, cost_usd=0.0)

    async def generate(self, prompt: str) -> ModelResponse:
        return ModelResponse(content=f"echo: {prompt[:80]}", tokens=1)

    async def stream(self, messages: list[ModelMessage]) -> AsyncIterator[str]:
        yield "stub"
