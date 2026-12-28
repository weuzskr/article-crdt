"""Stockage local en mémoire : version courante et versions divergentes (siblings)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.clocks import VectorClock


@dataclass
class Version:
    value: Any
    timestamp: tuple[int, int]
    vector_clock: VectorClock | None
    op_id: tuple[int, int]
    source_node: int
    oracle_vc: VectorClock


def _canonical(value: Any) -> Any:
    if hasattr(value, "canonical"):
        return value.canonical()
    if isinstance(value, dict):
        return repr(sorted((k, _canonical(v)) for k, v in value.items()))
    if isinstance(value, (set, frozenset)):
        return repr(sorted(value, key=repr))
    return repr(value)


class StorageEngine:
    def __init__(self) -> None:
        self._data: dict[str, Version] = {}
        self._siblings: dict[str, list[Version]] = {}

    def get(self, key: str) -> Version | None:
        return self._data.get(key)

    def put(self, key: str, version: Version) -> None:
        self._data[key] = version

    def siblings(self, key: str) -> list[Version]:
        return list(self._siblings.get(key, ()))

    def add_sibling(self, key: str, version: Version) -> None:
        sibs = self._siblings.setdefault(key, [])
        if all(s.op_id != version.op_id for s in sibs):
            sibs.append(version)

    def clear_siblings(self, key: str) -> None:
        self._siblings.pop(key, None)

    def versions(self, key: str) -> list[Version]:
        """Antichaîne des versions maximales connues : courante + siblings."""
        cur = self._data.get(key)
        return ([cur] if cur is not None else []) + list(self._siblings.get(key, ()))

    def set_versions(self, key: str, winner: Version, others: list[Version]) -> None:
        self._data[key] = winner
        if others:
            self._siblings[key] = list(others)
        else:
            self._siblings.pop(key, None)

    def keys(self) -> set[str]:
        return set(self._data)

    def snapshot(self) -> dict[str, tuple]:
        return {
            k: (_canonical(v.value), tuple(sorted(s.op_id for s in self._siblings.get(k, ()))))
            for k, v in self._data.items()
        }
