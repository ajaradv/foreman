"""Lightweight in-process event bus."""

from __future__ import annotations

from collections import defaultdict
from typing import Callable

from foreman.events.types import Event

Listener = Callable[[Event], None]


class EventBus:
    def __init__(self) -> None:
        self._listeners: dict[str, list[Listener]] = defaultdict(list)
        self._global: list[Listener] = []

    def subscribe(self, event_type: str, listener: Listener) -> None:
        self._listeners[event_type].append(listener)

    def subscribe_all(self, listener: Listener) -> None:
        self._global.append(listener)

    def emit(self, event: Event) -> None:
        for listener in self._listeners.get(event.type, []):
            listener(event)
        for listener in self._global:
            listener(event)

    def publish(self, event_type: str, payload: dict | None = None) -> Event:
        event = Event(type=event_type, payload=payload or {})
        self.emit(event)
        return event
