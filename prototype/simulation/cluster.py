"""Cluster simulé : nœuds, réseau, file d'événements et métriques."""
from __future__ import annotations

import random
from typing import Any

from config import Mode, SimConfig
from core.clocks import Ordering
from core.metadata import MetadataManager
from core.operation import Operation, OpKind
from core.replica_node import ReplicaNode
from replication.manager import PropagationHooks
from replication.messages import BatchMessage, SyncPush, SyncRequest, SyncResponse
from simulation.events import EventQueue
from simulation.metrics import Metrics
from simulation.simnet import SimNetwork


class Cluster:
    def __init__(self, cfg: SimConfig, mode: Mode, metadata: MetadataManager, seed: int) -> None:
        self.cfg = cfg
        self.mode = mode
        self.metadata = metadata
        self.rng = random.Random(seed)
        self.queue = EventQueue()
        self.metrics = Metrics()
        self.pending_deliveries = 0     # livraisons (écriture, réplique distante) pas encore arrivées
        self.load_end_ms = 0.0          # instant de la dernière opération cliente soumise
        self.network = SimNetwork(cfg, random.Random(seed + 1), self.queue, self._deliver)
        self.prop_rng = random.Random(seed + 2)     # tirages des protocoles de propagation
        hooks = PropagationHooks(now=lambda: self.queue.now, schedule=self.queue.schedule,
                                 rng=self.prop_rng, n_nodes=cfg.n_nodes, mode=mode,
                                 load_end=lambda: self.load_end_ms,
                                 pending=lambda: self.pending_deliveries)
        drifts = [self.rng.uniform(-cfg.clock_drift_ms, cfg.clock_drift_ms) for _ in range(cfg.n_nodes)]
        self.nodes: dict[int, ReplicaNode] = {
            i: ReplicaNode(i, cfg, mode, metadata, self.queue, self.network, self.metrics,
                           sim_now=lambda: self.queue.now, drift_ms=drifts[i],
                           on_emit=self._on_emit, on_first_delivery=self.on_first_delivery,
                           hooks=hooks)
            for i in range(cfg.n_nodes)
        }
        self._ran = False

    # ---- pilotage ----------------------------------------------------------
    def _deliver(self, dst: int, msg: Any, src: int) -> None:
        node = self.nodes[dst]
        if isinstance(msg, Operation):
            node.deliver(msg)
        elif isinstance(msg, BatchMessage):
            for op in msg.ops:
                node.deliver(op)
        elif isinstance(msg, (SyncRequest, SyncResponse, SyncPush)):
            node.replication.on_sync(msg, src)
        else:
            raise TypeError(f"message inconnu : {type(msg).__name__}")

    def _on_emit(self) -> None:
        self.pending_deliveries += self.cfg.n_nodes - 1

    def on_first_delivery(self) -> None:
        self.pending_deliveries -= 1

    def submit(self, at_ms: float, node_id: int, kind: OpKind, key: str, payload: Any) -> None:
        self.load_end_ms = max(self.load_end_ms, at_ms)
        self.queue.schedule(at_ms, lambda: self.nodes[node_id].submit(kind, key, payload))

    def partition(self, groups: list[set[int]], start: float, end: float) -> None:
        self.network.partition(groups, start, end)

    def run(self) -> None:
        self.queue.run()
        self._ran = True

    # ---- observation -------------------------------------------------------
    @property
    def makespan_ms(self) -> float:
        return self.queue.now

    def converged(self) -> bool:
        snaps = [n.snapshot() for n in self.nodes.values()]
        return all(s == snaps[0] for s in snaps[1:])

    def convergence_ms(self, since: float) -> float:
        return max(0.0, self.metrics.last_state_change_ms - since)

    @property
    def busy_fraction(self) -> float:
        """Taux d'occupation moyen des nœuds (temps de service / durée simulée)."""
        if not self.queue.now:
            return 0.0
        return sum(n.busy_ms for n in self.nodes.values()) / (self.cfg.n_nodes * self.queue.now)

    def per_write_metrics(self) -> dict[str, int]:
        """Comptabilité par écriture, indépendante du nombre de nœuds, établie
        sur l'état final (convergé) du nœud 0.

        Une écriture est « en conflit » si une réplique l'a observée concurrente à
        une autre écriture de la même clé. Son sort final est exactement l'un de :
        - merged       : clé CRDT (modes CRDT/HYBRID), l'écriture est dans l'état fusionné ;
        - exposed      : c'est la version exposée ;
        - incorporated : une version survivante en descend par lecture-modification-
                         écriture (chaîne des valeurs `based_on`), sans qu'elle survive elle-même ;
        - signaled     : elle a été exposée à l'application comme sibling (hybride seulement),
                         même si l'application l'a ensuite écrasée sans la réconcilier ;
        - lost         : ni survivante ni incorporée : son effet a disparu (perte silencieuse) ;
        - tolerated    : idem sur une clé déclarée tolérante (hybride).
        Dans les modes purs, un sibling interne n'est pas exposé : il compte comme perdu
        et sa chaîne n'incorpore rien.
        """
        m = self.metrics
        node = self.nodes[0]
        counts = {k: 0 for k in ("w_total", "w_conflicted", "w_merged", "w_exposed", "w_signaled",
                                 "w_incorporated", "w_lost", "w_tolerated", "w_inverted")}
        counts["w_total"] = len(m.writes_log)
        counts["w_inverted"] = len(m.inverted_ops)
        based_on = {op_id: base for _, op_id, base in m.writes_log}
        key_of = {op_id: key for key, op_id, _ in m.writes_log}
        signaled_by_key: dict[str, list] = {}
        for op_id in m.signaled_ops:
            signaled_by_key.setdefault(key_of[op_id], []).append(op_id)
        chains: dict[str, set] = {}

        def chain_of(key: str) -> set:
            """Écritures incorporées dans la valeur exposée ou (hybride) dans une
            version signalée à l'application, en suivant la chaîne `based_on`."""
            found = chains.get(key)
            if found is not None:
                return found
            cur_v = node.storage.get(key)
            roots = [cur_v.op_id] if cur_v is not None else []
            if self.mode is Mode.HYBRID:
                roots += signaled_by_key.get(key, [])
            found = set()
            for root in roots:
                cur = root
                while cur is not None and cur not in found:
                    found.add(cur)
                    cur = based_on.get(cur)
            chains[key] = found
            return found

        for key, op_id, _base in m.writes_log:
            if op_id not in m.conflicted_ops:
                continue
            counts["w_conflicted"] += 1
            md = self.metadata.get(key)
            if node._uses_crdt(md):
                counts["w_merged"] += 1
                continue
            cur = node.storage.get(key)
            if cur is not None and cur.op_id == op_id:
                counts["w_exposed"] += 1
            elif op_id in m.signaled_ops:
                counts["w_signaled"] += 1
            elif op_id in chain_of(key):
                counts["w_incorporated"] += 1
            elif self.mode is Mode.HYBRID and md.loss_tolerant:
                counts["w_tolerated"] += 1
            else:
                counts["w_lost"] += 1
        return counts
