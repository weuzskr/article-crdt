"""CRDT à état (CvRDT) : G-Counter, PN-Counter, OR-Set, LWW-Register.

Toutes les opérations de mutation retournent un *delta* (un état partiel) à
propager ; `merge` est pur et retourne un nouvel objet. Les tailles encodées
suivent les formules fixées par la spécification (section 5.10) :

- G-Counter   : 4 + 10 · entrées
- PN-Counter  : taille(inc) + taille(dec)
- OR-Set      : 4 + 12 · (tags vivants + tombstones)
- LWW-Register: 8 + 2
"""
from __future__ import annotations

import random
from typing import Any, Hashable

from core.metadata import DataType


class GCounter:
    __slots__ = ("values",)

    def __init__(self, values: dict[int, int] | None = None) -> None:
        # Les entrées nulles sont omises : {n: 0} et {} désignent le même état.
        self.values: dict[int, int] = {k: v for k, v in (values or {}).items() if v != 0}

    def increment(self, node_id: int, delta: int = 1) -> "GCounter":
        if delta < 0:
            raise ValueError("G-Counter : delta négatif interdit")
        self.values[node_id] = self.values.get(node_id, 0) + delta
        return GCounter({node_id: self.values[node_id]})

    def value(self) -> int:
        return sum(self.values.values())

    def merge(self, other: "GCounter") -> "GCounter":
        merged = dict(self.values)
        for k, v in other.values.items():
            if v > merged.get(k, 0):
                merged[k] = v
        return GCounter(merged)

    def canonical(self) -> tuple:
        return ("G", tuple(sorted(self.values.items())))

    def copy(self) -> "GCounter":
        return GCounter(self.values)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, GCounter) and self.values == other.values


class PNCounter:
    __slots__ = ("inc", "dec")

    def __init__(self, inc: GCounter | None = None, dec: GCounter | None = None) -> None:
        self.inc = inc.copy() if inc else GCounter()
        self.dec = dec.copy() if dec else GCounter()

    def increment(self, node_id: int, delta: int = 1) -> "PNCounter":
        return PNCounter(self.inc.increment(node_id, delta), None)

    def decrement(self, node_id: int, delta: int = 1) -> "PNCounter":
        return PNCounter(None, self.dec.increment(node_id, delta))

    def value(self) -> int:
        return self.inc.value() - self.dec.value()

    def merge(self, other: "PNCounter") -> "PNCounter":
        return PNCounter(self.inc.merge(other.inc), self.dec.merge(other.dec))

    def canonical(self) -> tuple:
        return ("PN", self.inc.canonical(), self.dec.canonical())

    def copy(self) -> "PNCounter":
        return PNCounter(self.inc, self.dec)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, PNCounter) and self.inc == other.inc and self.dec == other.dec


class ORSet:
    """Observed-Remove Set : chaque ajout porte un tag unique ; une suppression
    retire les tags observés (tombstones). Sémantique add-wins."""

    __slots__ = ("tags", "tombstones")

    def __init__(self, tags: dict[Hashable, set] | None = None, tombstones: set | None = None) -> None:
        self.tags: dict[Hashable, set] = {k: set(v) for k, v in (tags or {}).items()}
        self.tombstones: set = set(tombstones or ())

    def add(self, elem: Hashable, tag: tuple[int, int]) -> "ORSet":
        self.tags.setdefault(elem, set()).add(tag)
        return ORSet({elem: {tag}}, None)

    def remove(self, elem: Hashable) -> "ORSet":
        observed = {t for t in self.tags.get(elem, ()) if t not in self.tombstones}
        self.tombstones |= observed
        return ORSet(None, observed)

    def value(self) -> set:
        return {e for e, ts in self.tags.items() if any(t not in self.tombstones for t in ts)}

    def merge(self, other: "ORSet") -> "ORSet":
        tags = {k: set(v) for k, v in self.tags.items()}
        for k, v in other.tags.items():
            tags.setdefault(k, set()).update(v)
        return ORSet(tags, self.tombstones | other.tombstones)

    def canonical(self) -> tuple:
        live = tuple(sorted(
            (repr(e), tuple(sorted(t for t in ts if t not in self.tombstones)))
            for e, ts in self.tags.items()
            if any(t not in self.tombstones for t in ts)
        ))
        return ("OR", live, tuple(sorted(self.tombstones)))

    def copy(self) -> "ORSet":
        return ORSet(self.tags, self.tombstones)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, ORSet) and self.canonical() == other.canonical()


class LWWRegister:
    __slots__ = ("val", "stamp")

    def __init__(self, val: Any = None, stamp: tuple[tuple[int, int], int] | None = None) -> None:
        self.val = val
        self.stamp = stamp  # ((l, c), node_id) : ordre total

    def set(self, value: Any, timestamp: tuple[int, int], node_id: int) -> "LWWRegister":
        stamp = (timestamp, node_id)
        if self.stamp is None or stamp > self.stamp:
            self.val, self.stamp = value, stamp
        return LWWRegister(value, stamp)

    def value(self) -> Any:
        return self.val

    def merge(self, other: "LWWRegister") -> "LWWRegister":
        if other.stamp is None:
            return self.copy()
        if self.stamp is None or other.stamp > self.stamp:
            return other.copy()
        return self.copy()

    def canonical(self) -> tuple:
        return ("LWW", repr(self.val), self.stamp)

    def copy(self) -> "LWWRegister":
        return LWWRegister(self.val, self.stamp)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, LWWRegister) and self.canonical() == other.canonical()


def new_state(data_type: DataType):
    if data_type is DataType.COUNTER:
        return PNCounter()
    if data_type is DataType.SET:
        return ORSet()
    if data_type is DataType.REGISTER:
        return LWWRegister()
    raise ValueError(f"Pas de CRDT pour {data_type}")


def encoded_size(state) -> int:
    if isinstance(state, GCounter):
        return 4 + 10 * len(state.values)
    if isinstance(state, PNCounter):
        return encoded_size(state.inc) + encoded_size(state.dec)
    if isinstance(state, ORSet):
        live = sum(len(ts) for ts in state.tags.values())
        return 4 + 12 * (live + len(state.tombstones))
    if isinstance(state, LWWRegister):
        return 8 + 2
    raise TypeError(f"État non reconnu : {type(state).__name__}")


def check_lattice_properties(samples: list, rng: random.Random, rounds: int = 50) -> list[str]:
    """Vérifie commutativité, associativité et idempotence de `merge` sur des
    permutations aléatoires d'échantillons du même type. Retourne les violations."""
    violations: list[str] = []
    by_type: dict[type, list] = {}
    for s in samples:
        by_type.setdefault(type(s), []).append(s)
    for typ, items in by_type.items():
        if len(items) < 3:
            continue
        for _ in range(rounds):
            a, b, c = rng.sample(items, 3)
            if a.merge(b).canonical() != b.merge(a).canonical():
                violations.append(f"{typ.__name__}: non commutatif")
            if a.merge(b).merge(c).canonical() != a.merge(b.merge(c)).canonical():
                violations.append(f"{typ.__name__}: non associatif")
            if a.merge(a).canonical() != a.canonical():
                violations.append(f"{typ.__name__}: non idempotent")
    return sorted(set(violations))
