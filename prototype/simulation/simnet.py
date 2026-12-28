"""Réseau simulé : latence, gigue, duplication et partition avec rétention.

Pendant une partition, les messages entre groupes distincts sont retenus et
livrés au rétablissement (anti-entropie simplifiée), ce qui garantit la
diffusion à terme (condition C3).
"""
from __future__ import annotations

import random
from typing import Any, Callable

from config import SimConfig
from simulation.events import EventQueue


class SimNetwork:
    def __init__(self, cfg: SimConfig, rng: random.Random, queue: EventQueue,
                 deliver: Callable[[int, Any, int], None]) -> None:
        self.cfg = cfg
        self.rng = rng
        self.queue = queue
        self._deliver = deliver
        self.messages_sent = 0
        self.messages_held = 0
        self._partitions: list[tuple[dict[int, int], float, float]] = []

    # ---- partition ---------------------------------------------------------
    def partition(self, groups: list[set[int]], start: float, end: float) -> None:
        group_of = {n: i for i, g in enumerate(groups) for n in g}
        self._partitions.append((group_of, start, end))

    def _blocked_until(self, src: int, dst: int) -> float | None:
        now = self.queue.now
        for group_of, start, end in self._partitions:
            if start <= now < end and group_of.get(src, -1) != group_of.get(dst, -2):
                return end
        return None

    # ---- envoi -------------------------------------------------------------
    def _latency(self) -> float:
        j = self.cfg.jitter_ms
        return self.cfg.latency_ms + (self.rng.uniform(-j, j) if j > 0 else 0.0)

    def send(self, src: int, dst: int, msg: Any) -> None:
        self.messages_sent += 1
        release = self._blocked_until(src, dst)
        base = self.queue.now
        if release is not None:
            self.messages_held += 1
            base = release
        at = base + self._latency()
        self.queue.schedule(at, lambda: self._deliver(dst, msg, src))
        if self.cfg.duplicate_rate > 0 and self.rng.random() < self.cfg.duplicate_rate:
            self.queue.schedule(at + self.cfg.latency_ms, lambda: self._deliver(dst, msg, src))

    def broadcast(self, src: int, msg: Any) -> int:
        sent = 0
        for dst in range(self.cfg.n_nodes):
            if dst != src:
                self.send(src, dst, msg)
                sent += 1
        return sent
