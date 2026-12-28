"""Types de base : opérations répliquées, stratégies, issues de résolution."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any

from core.clocks import VectorClock

if TYPE_CHECKING:  # pragma: no cover
    from core.storage import Version


class OpKind(Enum):
    REGISTER = "register"
    COUNTER_DELTA = "counter_delta"
    SET_ADD = "set_add"
    SET_REMOVE = "set_remove"
    RESERVATION = "reservation"


class Strategy(Enum):
    BUSINESS = "business"
    CRDT = "crdt"
    VECTOR = "vector"
    LWW = "lww"
    NONE = "none"


class Outcome(Enum):
    APPLIED = "applied"              # pas de conflit, appliquée directement
    STALE = "stale"                  # causalement dépassée, ignorée
    MERGED = "merged"                # fusion sans perte
    SIGNALED = "signaled"            # perdante conservée comme sibling
    SILENT_LOSS = "silent_loss"      # perdante écartée sans fusion ni signal
    TOLERATED_LOSS = "tolerated_loss"  # perte sur clé déclarée tolérante


@dataclass(frozen=True)
class Operation:
    key: str
    kind: OpKind
    payload: Any
    timestamp: tuple[int, int]
    vector_clock: VectorClock | None
    source_node: int
    op_id: tuple[int, int]
    oracle_vc: VectorClock


@dataclass
class Resolution:
    version: "Version"
    strategy: Strategy
    outcome: Outcome
    discarded: "Version | None"
    cpu_ns: int = 0
