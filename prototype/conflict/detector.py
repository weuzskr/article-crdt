"""Détecteur de conflits (algorithme 1 de l'article)."""
from __future__ import annotations

from enum import Enum

from conflict.strategies.lww import version_rank
from core.clocks import Ordering
from core.operation import Operation
from core.storage import Version


class Decision(Enum):
    APPLY = "apply"        # causalement postérieure : appliquer
    STALE = "stale"        # causalement antérieure ou égale : ignorer
    CONFLICT = "conflict"  # concurrente


class DetectionMode(Enum):
    TIMESTAMP = "timestamp"  # LWW classique : jamais de conflit détecté
    VECTOR = "vector"        # comparaison d'horloges vectorielles


class ConflictDetector:
    def __init__(self, mode: DetectionMode) -> None:
        self.mode = mode

    def detect(self, local: Version | None, op: Operation) -> Decision:
        if local is None:
            return Decision.APPLY
        if self.mode is DetectionMode.TIMESTAMP:
            incoming = Version(op.payload, op.timestamp, op.vector_clock,
                               op.op_id, op.source_node, op.oracle_vc)
            newer = version_rank(incoming) > version_rank(local)
            return Decision.APPLY if newer else Decision.STALE
        if local.vector_clock is None or op.vector_clock is None:
            raise ValueError("Mode vectoriel sans horloge vectorielle")
        rel = local.vector_clock.compare(op.vector_clock)
        if rel is Ordering.BEFORE:
            return Decision.APPLY
        if rel is Ordering.CONCURRENT:
            return Decision.CONFLICT
        return Decision.STALE
