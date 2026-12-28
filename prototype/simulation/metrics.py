"""Collecte des métriques d'une exécution (voir spec, section 5.10)."""
from __future__ import annotations

from statistics import mean, median

from config import Mode
from conflict.strategies.crdt import encoded_size
from core.operation import Operation, Outcome, Resolution, Strategy

# Encodage des métadonnées par message, commun à toutes les configurations
# (spec 5.10 et Task 9 du plan) :
#   identifiant d'opération (nœud 2 + séquence 8)      : 10 octets
#   horodatage (HLC ou physique, 64 bits)               :  8 octets
#   horloge vectorielle dense (VC-pur, CRDT-pur)        :  8 · N octets
#   horloge vectorielle éparse (hybride)                :  4 + 10 · entrées
#   delta CRDT                                          : encoded_size(payload)
# La valeur applicative n'est jamais comptée.
OP_ID_BYTES = 10
TIMESTAMP_BYTES = 8


def metadata_bytes_for(op: Operation, mode: Mode, n_nodes: int) -> int:
    size = OP_ID_BYTES + TIMESTAMP_BYTES
    if hasattr(op.payload, "merge"):           # delta CRDT : son état tient lieu de métadonnée
        size += encoded_size(op.payload)
    if op.vector_clock is not None:
        if mode is Mode.HYBRID:
            size += 4 + 10 * len(op.vector_clock.entries())
        else:
            size += 8 * n_nodes
    return size


def _p95(values: list) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return float(s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))])


class Metrics:
    def __init__(self) -> None:
        self.client_ops = 0
        self.reads = 0
        self.writes = 0
        self.deliveries = 0
        self.duplicates = 0
        self.applied = 0
        self.stale = 0
        self.conflicts_detected = 0
        self.conflicts_true = 0
        self.merged = 0
        self.signaled = 0
        self.silent_loss = 0
        self.tolerated_loss = 0
        self.causal_inversions = 0
        self.by_strategy: dict[Strategy, int] = {s: 0 for s in Strategy}
        self.cpu_ns_by_strategy: dict[Strategy, list[int]] = {s: [] for s in Strategy}
        self.selection_ns: list[int] = []
        self.cpu_local_write_ns: list[int] = []
        self.cpu_apply_ns: list[int] = []
        self.metadata_bytes = 0
        self.messages = 0
        self.conflicted_ops: set[tuple[int, int]] = set()   # écritures impliquées dans un conflit
        self.inverted_ops: set[tuple[int, int]] = set()     # écritures victimes d'une inversion causale
        self.signaled_ops: set[tuple[int, int]] = set()     # écritures exposées comme sibling (hybride)
        self.writes_log: list[tuple[str, tuple[int, int], tuple[int, int] | None]] = []
        self.last_state_change_ms = 0.0
        self.last_write_ms = 0.0
        self.emit_ms: dict[tuple[int, int], float] = {}        # instant d'émission par écriture
        self.visibility_ms: dict[tuple[int, int], float] = {}  # délai jusqu'à la dernière réplique

    def record_visibility(self, op_id: tuple[int, int], now: float) -> None:
        """Délai de visibilité d'une écriture : on garde le plus long sur les répliques.

        Une opération dont l'émission n'a pas été observée (injectée par un test,
        sans écriture locale) n'a pas de délai mesurable et est ignorée."""
        emitted = self.emit_ms.get(op_id)
        if emitted is None:
            return
        delay = now - emitted
        if delay > self.visibility_ms.get(op_id, -1.0):
            self.visibility_ms[op_id] = delay

    def record(self, resolution: Resolution, key: str) -> None:
        self.by_strategy[resolution.strategy] += 1
        self.cpu_ns_by_strategy[resolution.strategy].append(resolution.cpu_ns)
        o = resolution.outcome
        if o is Outcome.MERGED:
            self.merged += 1
        elif o is Outcome.SIGNALED:
            self.signaled += 1
        elif o is Outcome.SILENT_LOSS:
            self.silent_loss += 1
        elif o is Outcome.TOLERATED_LOSS:
            self.tolerated_loss += 1

    def summary(self) -> dict:
        out: dict = {
            "client_ops": self.client_ops, "reads": self.reads, "writes": self.writes,
            "deliveries": self.deliveries, "duplicates": self.duplicates,
            "applied": self.applied, "stale": self.stale,
            "conflicts_detected": self.conflicts_detected, "conflicts_true": self.conflicts_true,
            "merged": self.merged, "signaled": self.signaled, "silent_loss": self.silent_loss,
            "tolerated_loss": self.tolerated_loss, "causal_inversions": self.causal_inversions,
            "messages": self.messages, "metadata_bytes": self.metadata_bytes,
            "metadata_bytes_per_msg": (self.metadata_bytes / self.messages) if self.messages else 0.0,
            "last_state_change_ms": self.last_state_change_ms, "last_write_ms": self.last_write_ms,
        }
        for s in Strategy:
            if s is Strategy.NONE:
                continue
            out[f"n_{s.value}"] = self.by_strategy[s]
        resolved = sum(self.by_strategy[s] for s in Strategy if s is not Strategy.NONE)
        for s in Strategy:
            if s is Strategy.NONE:
                continue
            out[f"share_{s.value}"] = (self.by_strategy[s] / resolved) if resolved else 0.0
        delays = list(self.visibility_ms.values())
        out["visibility_ms_p50"] = float(median(delays)) if delays else 0.0
        out["visibility_ms_p95"] = _p95(delays)
        out["visibility_ms_mean"] = float(mean(delays)) if delays else 0.0
        out["messages_per_write"] = (self.messages / self.writes) if self.writes else 0.0
        out["metadata_bytes_per_write"] = (self.metadata_bytes / self.writes) if self.writes else 0.0
        # Colonnes CPU en fin de dictionnaire (exclues du critère de reproductibilité).
        for s in Strategy:
            if s is Strategy.NONE:
                continue
            vals = self.cpu_ns_by_strategy[s]
            out[f"cpu_{s.value}_ns_p50"] = float(median(vals)) if vals else 0.0
            out[f"cpu_{s.value}_ns_p95"] = _p95(vals)
        pooled = [v for s in Strategy if s is not Strategy.NONE for v in self.cpu_ns_by_strategy[s]]
        for name, vals in (("selection", self.selection_ns), ("cpu_local_write", self.cpu_local_write_ns),
                           ("cpu_apply", self.cpu_apply_ns), ("cpu_resolution", pooled)):
            out[f"{name}_ns_p50"] = float(median(vals)) if vals else 0.0
            out[f"{name}_ns_p95"] = _p95(vals)
        return out
