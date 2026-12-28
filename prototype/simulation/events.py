"""File d'événements à temps discret (millisecondes simulées)."""
from __future__ import annotations

import heapq
from typing import Callable


class EventQueue:
    def __init__(self) -> None:
        self.now: float = 0.0
        self._heap: list[tuple[float, int, Callable[[], None]]] = []
        self._seq = 0

    def schedule(self, at: float, fn: Callable[[], None]) -> None:
        if at < self.now:
            at = self.now
        self._seq += 1
        heapq.heappush(self._heap, (at, self._seq, fn))

    def pending(self) -> int:
        return len(self._heap)

    def run(self) -> None:
        while self._heap:
            at, _, fn = heapq.heappop(self._heap)
            self.now = at
            fn()
