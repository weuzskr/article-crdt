"""Métadonnées par clé : déclarées statiquement, identiques sur toutes les
répliques (condition C1 de la Proposition 1)."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class DataType(Enum):
    OPAQUE = "opaque"
    COUNTER = "counter"
    SET = "set"
    REGISTER = "register"
    RESERVATION = "reservation"


_CRDT_TYPES = frozenset({DataType.COUNTER, DataType.SET, DataType.REGISTER})


@dataclass(frozen=True)
class KeyMetadata:
    data_type: DataType
    business_rule: str | None = None
    causality_required: bool = True   # CAUSALITY_BY_DEFAULT = True

    def __post_init__(self) -> None:
        if self.business_rule is not None:
            if self.is_crdt:
                raise ValueError("Une règle métier exige une clé sans CRDT")
            if not self.causality_required:
                raise ValueError("Une règle métier exige une horloge vectorielle")

    @property
    def is_crdt(self) -> bool:
        return self.data_type in _CRDT_TYPES

    @property
    def loss_tolerant(self) -> bool:
        return self.data_type is DataType.OPAQUE and not self.causality_required


class MetadataManager:
    def __init__(self, table: dict[str, KeyMetadata], default: KeyMetadata) -> None:
        self._table = dict(table)
        self._default = default

    def get(self, key: str) -> KeyMetadata:
        return self._table.get(key, self._default)
