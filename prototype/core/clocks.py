"""Horloges : vectorielle éparse, physique simulée et logique hybride (HLC)."""
from __future__ import annotations

from enum import Enum
from typing import Callable


class Ordering(Enum):
    BEFORE = "before"
    AFTER = "after"
    EQUAL = "equal"
    CONCURRENT = "concurrent"


class VectorClock:
    """Horloge vectorielle éparse : seules les entrées non nulles sont stockées."""

    __slots__ = ("_v",)

    def __init__(self, entries: dict[int, int] | None = None) -> None:
        self._v: dict[int, int] = dict(entries) if entries else {}

    def increment(self, node_id: int) -> None:
        self._v[node_id] = self._v.get(node_id, 0) + 1

    def merge(self, other: "VectorClock") -> None:
        for k, v in other._v.items():
            if v > self._v.get(k, 0):
                self._v[k] = v

    def compare(self, other: "VectorClock") -> Ordering:
        a, b = self._v, other._v
        less = greater = False
        for k, v in a.items():
            w = b.get(k, 0)
            if v < w:
                if greater:
                    return Ordering.CONCURRENT
                less = True
            elif v > w:
                if less:
                    return Ordering.CONCURRENT
                greater = True
        if not less:
            for k, w in b.items():
                if w > a.get(k, 0):
                    if greater:
                        return Ordering.CONCURRENT
                    less = True
                    break
        if less:
            return Ordering.BEFORE
        if greater:
            return Ordering.AFTER
        return Ordering.EQUAL

    def copy(self) -> "VectorClock":
        return VectorClock(self._v)

    def score(self) -> int:
        return sum(self._v.values())

    def entries(self) -> dict[int, int]:
        return dict(self._v)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, VectorClock) and self._v == other._v

    def __hash__(self) -> int:
        return hash(tuple(sorted(self._v.items())))

    def __repr__(self) -> str:
        return f"VC({dict(sorted(self._v.items()))})"


class PhysicalClock:
    """Horloge physique d'un nœud : temps simulé décalé d'une dérive constante."""

    def __init__(self, sim_now: Callable[[], float], drift_ms: float) -> None:
        self._sim_now = sim_now
        self.drift_ms = drift_ms

    def now_ms(self) -> float:
        return self._sim_now() + self.drift_ms


class HybridLogicalClock:
    """HLC de Kulkarni et al. (2014) : (l, c) avec l en millisecondes entières."""

    def __init__(self, physical: PhysicalClock) -> None:
        self._phys = physical
        self._l = 0
        self._c = 0

    def value(self) -> tuple[int, int]:
        return (self._l, self._c)

    def tick(self) -> tuple[int, int]:
        pt = int(self._phys.now_ms())
        if pt > self._l:
            self._l, self._c = pt, 0
        else:
            self._c += 1
        return (self._l, self._c)

    def receive(self, remote: tuple[int, int]) -> tuple[int, int]:
        pt = int(self._phys.now_ms())
        rl, rc = remote
        new_l = max(self._l, rl, pt)
        if new_l == self._l == rl:
            self._c = max(self._c, rc) + 1
        elif new_l == self._l:
            self._c += 1
        elif new_l == rl:
            self._c = rc + 1
        else:
            self._c = 0
        self._l = new_l
        return (self._l, self._c)
