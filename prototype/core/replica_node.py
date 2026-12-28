"""Nœud réplique : serveur FIFO à temps de service, écriture locale,
réception des mises à jour distantes, détection et résolution.

Représentation par mode (spec, sections 5.1 et 5.4) :

- LWW    : horodatage physique dérivé, pas d'horloge vectorielle, toutes les
           clés en sémantique registre (perte silencieuse, inversions possibles).
- VECTOR : HLC + horloge vectorielle par clé encodée dense (8·N octets).
- CRDT   : delta CRDT pour les clés fusionnables, sinon comme VECTOR mais
           arbitrage LWW.
- HYBRID : delta CRDT pour les clés fusionnables ; HLC + VC éparse par clé pour
           les clés causales et métier ; HLC seul pour les clés tolérantes.

État d'une clé non CRDT en détection vectorielle : l'antichaîne des versions
maximales (gagnant exposé + siblings), fonction du seul ensemble des opérations
reçues, donc indépendante de l'ordre de livraison.

Oracle causal (tous modes, jamais transmis ni compté) : front des opérations
maximales vues par clé et par nœud, avec leurs identifiants. Il sert à :
- `conflicts_true` : réception d'une opération concurrente au front ;
- `conflicted_ops` : identifiants des écritures impliquées dans un conflit ;
- `causal_inversions` / `inverted_ops` : décision d'horodatage contraire à la
  relation causale réelle (modes à détection par horodatage uniquement).

`Metrics.writes_log` journalise pour chaque écriture locale la version stockée sur
laquelle elle a été calculée (`based_on`) : c'est la chaîne des valeurs, distincte
de la connaissance causale, qui décide en fin d'exécution si une écriture a été
incorporée ou perdue (`Cluster.per_write_metrics`).

Comptabilité par livraison (compteurs `Metrics`) : `silent_loss` = toute version
écartée sans fusion ni sibling, y compris les inversions ; `tolerated_loss` =
idem sur une clé déclarée tolérante (hybride). La comptabilité par écriture,
indépendante du nombre de nœuds, est calculée en fin d'exécution par
`Cluster.per_write_metrics` à partir de `Metrics.writes_log` et de l'état final.

Fenêtres de mesure CPU : `cpu_local_write_ns` et `cpu_apply_ns` ne couvrent que
le travail qu'un vrai nœud ferait (horloges, détection, résolution, stockage) ;
l'oracle, le comptage d'octets et la planification réseau en sont exclus.
"""
from __future__ import annotations

import random
import time
from collections import deque
from typing import Any, Callable

from config import Mode, SimConfig
from conflict.detector import ConflictDetector, Decision, DetectionMode
from conflict.resolver import HybridResolver
from conflict.strategies.crdt import LWWRegister, new_state
from core.clocks import HybridLogicalClock, Ordering, PhysicalClock, VectorClock
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.operation import Operation, OpKind, Outcome, Resolution, Strategy
from core.seen_operations import SeenOperations
from core.storage import StorageEngine, Version
from replication.manager import PropagationHooks, make_replication
from simulation.events import EventQueue
from simulation.metrics import Metrics
from simulation.simnet import SimNetwork


def _as_op(key: str, kind: OpKind, v: Version) -> Operation:
    return Operation(key, kind, v.value, v.timestamp, v.vector_clock, v.source_node, v.op_id, v.oracle_vc)


class ReplicaNode:
    def __init__(self, node_id: int, cfg: SimConfig, mode: Mode, metadata: MetadataManager,
                 queue: EventQueue, network: SimNetwork, metrics: Metrics,
                 sim_now: Callable[[], float], drift_ms: float,
                 on_emit: Callable[[], None] = lambda: None,
                 on_first_delivery: Callable[[], None] = lambda: None,
                 hooks: PropagationHooks | None = None) -> None:
        self.node_id = node_id
        self.cfg = cfg
        self.mode = mode
        self.metadata = metadata
        self.queue = queue
        self.metrics = metrics
        self.on_emit = on_emit
        self.on_first_delivery = on_first_delivery
        self.storage = StorageEngine()
        self.physical = PhysicalClock(sim_now, drift_ms)
        self.hlc = HybridLogicalClock(self.physical)
        self.resolver = HybridResolver(metadata, mode)
        if hooks is None:       # nœud construit hors d'un cluster (tests unitaires)
            hooks = PropagationHooks(now=lambda: queue.now, schedule=queue.schedule,
                                     rng=random.Random(0), n_nodes=cfg.n_nodes, mode=mode,
                                     load_end=lambda: 0.0, pending=lambda: 0)
        self.replication = make_replication(self, network, hooks)
        self._det_ts = ConflictDetector(DetectionMode.TIMESTAMP)
        self._det_vc = ConflictDetector(DetectionMode.VECTOR)
        self.key_vc: dict[str, VectorClock] = {}      # VC transportée (modes VECTOR/CRDT/HYBRID)
        self.oracle: dict[str, VectorClock] = {}      # oracle causal (fusion de tout ce qui est vu)
        self.oracle_front: dict[str, list[tuple[tuple[int, int], VectorClock]]] = {}
        self.seen = SeenOperations()
        self.inbox: deque = deque()
        self.busy_until = 0.0
        self.busy_ms = 0.0
        self.last_op: Operation | None = None
        self._busy = False
        self._seq = 0

    # ------------------------------------------------------------------ API
    def submit(self, kind: OpKind, key: str, payload: Any) -> None:
        self.metrics.client_ops += 1
        self.inbox.append(("local", kind, key, payload))
        self._kick()

    def deliver(self, op: Operation) -> None:
        self.metrics.deliveries += 1
        if not self.seen.add_if_new(op.op_id):
            self.metrics.duplicates += 1
            return
        self.on_first_delivery()
        self.inbox.append(("remote", op))
        self._kick()

    def read(self, key: str) -> Any:
        v = self.storage.get(key)
        if v is None:
            return None
        return v.value.value() if hasattr(v.value, "value") else v.value

    def snapshot(self) -> dict:
        return self.storage.snapshot()

    # ----------------------------------------------------------- serveur FIFO
    def _kick(self) -> None:
        if not self._busy and self.inbox:
            self._busy = True
            self.queue.schedule(self.queue.now, self._process)

    def _process(self) -> None:
        item = self.inbox.popleft()
        if item[0] == "local":
            service_key, changed, core_ns = self._handle_local(item[1], item[2], item[3])
            self.metrics.cpu_local_write_ns.append(core_ns)
        else:
            service_key, changed, core_ns = self._handle_remote(item[1])
            if service_key == "apply":
                self.metrics.cpu_apply_ns.append(core_ns)
        service_ms = self.cfg.service_us[service_key] / 1000.0
        self.busy_until = self.queue.now + service_ms
        self.busy_ms += service_ms
        if changed:
            self.metrics.last_state_change_ms = max(self.metrics.last_state_change_ms, self.busy_until)
        self.queue.schedule(self.busy_until, self._done)

    def _done(self) -> None:
        self._busy = False
        self._kick()

    # ------------------------------------------------------- représentation
    def _uses_crdt(self, md: KeyMetadata) -> bool:
        return self.mode in (Mode.CRDT, Mode.HYBRID) and md.is_crdt

    def _carries_vc(self, md: KeyMetadata) -> bool:
        if self.mode is Mode.LWW:
            return False
        if self.mode is Mode.VECTOR:
            return True
        if self.mode is Mode.CRDT:
            return not md.is_crdt
        return (not md.is_crdt) and md.causality_required

    def _detector(self, md: KeyMetadata) -> ConflictDetector:
        return self._det_vc if self._carries_vc(md) else self._det_ts

    def _next_timestamp(self) -> tuple[int, int]:
        self._seq += 1
        if self.mode is Mode.LWW:
            return (int(self.physical.now_ms()), self._seq)
        return self.hlc.tick()

    @staticmethod
    def _vc_for(table: dict[str, VectorClock], key: str) -> VectorClock:
        vc = table.get(key)
        if vc is None:
            vc = table[key] = VectorClock()
        return vc

    # ------------------------------------------------------------ oracle causal
    def _oracle_observe(self, key: str, op_id: tuple[int, int], vc: VectorClock) -> str:
        """Classe une opération par rapport au front des opérations maximales vues
        pour la clé ('stale', 'causal', 'concurrent'), met le front à jour et
        marque les écritures impliquées dans un conflit."""
        front = self.oracle_front.get(key)
        if not front:
            self.oracle_front[key] = [(op_id, vc.copy())]
            self._vc_for(self.oracle, key).merge(vc)
            return "causal"
        kept: list[tuple[tuple[int, int], VectorClock]] = []
        concurrent_with: list[tuple[int, int]] = []
        for fid, f in front:
            r = vc.compare(f)
            if r is Ordering.BEFORE or r is Ordering.EQUAL:
                return "stale"            # dominée : le front ne change pas
            if r is Ordering.AFTER:
                continue                  # f est dominée par vc : retirée du front
            concurrent_with.append(fid)
            kept.append((fid, f))
        kept.append((op_id, vc.copy()))
        self.oracle_front[key] = kept
        self._vc_for(self.oracle, key).merge(vc)
        if not concurrent_with:
            return "causal"
        self.metrics.conflicted_ops.add(op_id)
        self.metrics.conflicted_ops.update(concurrent_with)
        return "concurrent"

    def _inversion(self, op_id: tuple[int, int]) -> None:
        self.metrics.causal_inversions += 1
        self.metrics.inverted_ops.add(op_id)

    # --------------------------------------------------------- écriture locale
    def _handle_local(self, kind: OpKind, key: str, payload: Any) -> tuple[str, bool, int]:
        md = self.metadata.get(key)
        oracle = self._vc_for(self.oracle, key)
        oracle.increment(self.node_id)
        local = self.storage.get(key)

        t0 = time.perf_counter_ns()
        ts = self._next_timestamp()
        op_id = (self.node_id, self._seq)
        vc: VectorClock | None = None
        if self._carries_vc(md):
            kvc = self._vc_for(self.key_vc, key)
            kvc.increment(self.node_id)
            vc = kvc.copy()
        if self._uses_crdt(md):
            state = local.value if local is not None else new_state(md.data_type)
            wire = self._crdt_delta(state, md, kind, payload, ts, op_id)
            new_value = state
        else:
            wire = new_value = self._register_value(local, kind, payload, ts)
        newv = Version(new_value, ts, vc, op_id, self.node_id, oracle.copy())
        if (local is not None and not self._uses_crdt(md)
                and self._detector(md).mode is DetectionMode.TIMESTAMP
                and self._det_ts.detect(local, _as_op(key, kind, newv)) is Decision.STALE):
            # LWW classique : une écriture locale horodatée plus tôt que la
            # version courante (horloge en retard) perd aussi localement.
            res = self.resolver.resolve(key, local, newv)
            self.storage.put(key, res.version)
            core_ns = time.perf_counter_ns() - t0
            self.metrics.record(res, key)
            self._inversion(op_id)        # l'écriture est causalement postérieure
        else:
            self.storage.put(key, newv)
            self.storage.clear_siblings(key)
            core_ns = time.perf_counter_ns() - t0

        self._oracle_observe(key, op_id, oracle)
        op = Operation(key, kind, wire, ts, vc, self.node_id, op_id, oracle.copy())
        self.seen.add_if_new(op_id)
        self.last_op = op
        self.metrics.writes += 1
        self.metrics.emit_ms[op_id] = self.queue.now
        self.on_emit()
        based_on = local.op_id if (local is not None and not self._uses_crdt(md)) else None
        self.metrics.writes_log.append((key, op_id, based_on))
        self.metrics.last_write_ms = max(self.metrics.last_write_ms, self.queue.now)
        self.replication.propagate(op)
        return "local_write", True, core_ns

    def _crdt_delta(self, state, md: KeyMetadata, kind: OpKind, payload: Any,
                    ts: tuple[int, int], op_id: tuple[int, int]):
        if md.data_type is DataType.COUNTER:
            if kind is not OpKind.COUNTER_DELTA:
                raise ValueError(f"Opération {kind} sur un compteur")
            return state.increment(self.node_id, payload) if payload >= 0 else state.decrement(self.node_id, -payload)
        if md.data_type is DataType.SET:
            if kind is OpKind.SET_ADD:
                return state.add(payload, op_id)
            if kind is OpKind.SET_REMOVE:
                return state.remove(payload)
            raise ValueError(f"Opération {kind} sur un ensemble")
        if isinstance(state, LWWRegister):
            return state.set(payload, ts, self.node_id)
        raise ValueError(f"Type CRDT inattendu pour {md.data_type}")

    def _register_value(self, local: Version | None, kind: OpKind, payload: Any, ts: tuple[int, int]) -> Any:
        cur = local.value if local is not None else None
        if kind is OpKind.COUNTER_DELTA:
            return (cur or 0) + payload
        if kind is OpKind.SET_ADD:
            return frozenset(cur or ()) | {payload}
        if kind is OpKind.SET_REMOVE:
            return frozenset(cur or ()) - {payload}
        if kind is OpKind.RESERVATION:
            return {**payload, "booked_at": payload.get("booked_at") or ts}
        return payload

    # ---------------------------------------------------- réception distante
    def _handle_remote(self, op: Operation) -> tuple[str, bool, int]:
        self.metrics.record_visibility(op.op_id, self.queue.now)
        md = self.metadata.get(op.key)
        local = self.storage.get(op.key)
        rel = self._oracle_observe(op.key, op.op_id, op.oracle_vc)
        if rel == "concurrent":
            self.metrics.conflicts_true += 1
        t0 = time.perf_counter_ns()
        if self.mode is not Mode.LWW:
            self.hlc.receive(op.timestamp)
        if op.vector_clock is not None:
            self._vc_for(self.key_vc, op.key).merge(op.vector_clock)
        if self._uses_crdt(md):
            service_key, changed = self._receive_crdt(op, md, local)
        elif self._detector(md).mode is DetectionMode.TIMESTAMP:
            service_key, changed = self._receive_timestamp(op, local, rel)
        else:
            service_key, changed = self._receive_vector(op)
        return service_key, changed, time.perf_counter_ns() - t0

    def _receive_crdt(self, op: Operation, md: KeyMetadata,
                      local: Version | None) -> tuple[str, bool]:
        incoming = Version(op.payload, op.timestamp, None, op.op_id,
                           op.source_node, op.oracle_vc)
        if local is None:
            incoming.value = new_state(md.data_type).merge(op.payload)
            self.storage.put(op.key, incoming)
            self.metrics.applied += 1
            return "crdt", True
        result = self.resolver.resolve(op.key, local, incoming)
        changed = result.version.value != local.value
        self.storage.put(op.key, result.version)
        self.metrics.record(result, op.key)
        return "crdt", changed

    def _receive_timestamp(self, op: Operation, local: Version | None, rel: str) -> tuple[str, bool]:
        """Détection par horodatage seul (LWW-pur, clés tolérantes de l'hybride)."""
        incoming = Version(op.payload, op.timestamp, op.vector_clock, op.op_id, op.source_node, op.oracle_vc)
        if local is None:
            self.storage.put(op.key, incoming)
            self.metrics.applied += 1
            return "apply", True
        if self._det_ts.detect(local, op) is Decision.APPLY:
            self.storage.put(op.key, incoming)
            self.metrics.applied += 1
            if rel == "concurrent":
                self._loss(op.key, local)
            if rel == "stale":          # une opération plus ancienne écrase une plus récente
                self._inversion(local.op_id)
                self._loss(op.key, local)
            return "apply", True
        self.metrics.stale += 1
        if rel == "concurrent":
            self._loss(op.key, incoming)
        if rel == "causal":             # une opération plus récente est écartée
            self._inversion(op.op_id)
            self._loss(op.key, incoming)
        return "apply", False

    def _loss(self, key: str, discarded: Version) -> None:
        md = self.metadata.get(key)
        res = Resolution(discarded, Strategy.LWW,
                         Outcome.TOLERATED_LOSS if (self.mode is Mode.HYBRID and md.loss_tolerant) else Outcome.SILENT_LOSS,
                         discarded, 0)
        if res.outcome is Outcome.TOLERATED_LOSS:
            self.metrics.tolerated_loss += 1
        else:
            self.metrics.silent_loss += 1

    def _receive_vector(self, op: Operation) -> tuple[str, bool]:
        """Détection vectorielle : l'état est l'antichaîne des versions maximales ;
        la valeur exposée est le gagnant de l'arbitrage sur cette antichaîne."""
        incoming = Version(op.payload, op.timestamp, op.vector_clock, op.op_id, op.source_node, op.oracle_vc)
        front = self.storage.versions(op.key)
        if not front:
            self.storage.put(op.key, incoming)
            self.metrics.applied += 1
            return "apply", True
        if incoming.vector_clock is None:
            raise ValueError("Réception vectorielle sans horloge vectorielle")
        ivc = incoming.vector_clock
        remaining: list[Version] = []
        for v in front:
            r = ivc.compare(v.vector_clock)
            if r is Ordering.BEFORE or r is Ordering.EQUAL:
                self.metrics.stale += 1
                return "apply", False
            if r is Ordering.CONCURRENT:
                remaining.append(v)
        if not remaining:
            self.storage.put(op.key, incoming)
            self.storage.clear_siblings(op.key)
            self.metrics.applied += 1
            return "apply", True
        self.metrics.conflicts_detected += 1
        self.metrics.selection_ns.append(self.resolver.selection_cost_ns(op.key))
        res = self.resolver.resolve(op.key, self.resolver.arbitrate(op.key, remaining), incoming)
        candidates = remaining + [incoming]
        winner = self.resolver.arbitrate(op.key, candidates)
        others = [v for v in candidates if v is not winner]
        self.storage.set_versions(op.key, winner, others)
        if self.mode is Mode.HYBRID:      # siblings exposés à l'application : écritures signalées
            self.metrics.signaled_ops.update(v.op_id for v in others)
        self.metrics.record(res, op.key)
        return res.strategy.value, True
