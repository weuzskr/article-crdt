"""Propagation des écritures locales vers les pairs (spec article 2, section 6).

Chaque nœud possède une stratégie de propagation, choisie par
`SimConfig.propagation` :

- `direct` : diffusion immédiate de chaque opération (comportement de l'article 1) ;
- `batch`  : file de sortie vidée `T` ms après la première opération en attente.

Le réseau reste un simple transport : la stratégie décide quand et quoi envoyer,
et tient le compte des messages et des octets de métadonnées.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

from config import Mode
from core.operation import Operation
from replication.log import OpLog
from replication.messages import (BATCH_HEADER_BYTES, BatchMessage, SyncPush,
                                  SyncRequest, SyncResponse, vector_bytes)
from simulation.metrics import metadata_bytes_for

if TYPE_CHECKING:  # pragma: no cover
    from core.replica_node import ReplicaNode
    from simulation.simnet import SimNetwork


@dataclass
class PropagationHooks:
    """Ce que le cluster met à la disposition des stratégies de propagation."""
    now: Callable[[], float]
    schedule: Callable[[float, Callable[[], None]], None]
    rng: random.Random
    n_nodes: int
    mode: Mode
    load_end: Callable[[], float]
    pending: Callable[[], int]


class ReplicationManager:
    def __init__(self, node: "ReplicaNode", network: "SimNetwork", hooks: PropagationHooks) -> None:
        self.node = node
        self.network = network
        self.hooks = hooks

    def propagate(self, op: Operation) -> int:
        """Prend en charge une opération locale ; retourne le nombre de messages envoyés aussitôt."""
        raise NotImplementedError

    def on_sync(self, msg: Any, src: int) -> None:
        raise NotImplementedError(f"{type(self).__name__} ne traite pas les messages de synchronisation")

    def count(self, msgs: int, metadata_bytes: int) -> None:
        self.node.metrics.messages += msgs
        self.node.metrics.metadata_bytes += metadata_bytes

    def _op_bytes(self, op: Operation) -> int:
        return metadata_bytes_for(op, self.hooks.mode, self.hooks.n_nodes)


class DirectReplication(ReplicationManager):
    """Diffusion immédiate à tous les pairs, une opération par message."""

    def propagate(self, op: Operation) -> int:
        sent = self.network.broadcast(self.node.node_id, op)
        self.count(sent, sent * self._op_bytes(op))
        return sent


class BatchReplication(ReplicationManager):
    """Journal par lots : la file de sortie part `T` ms après sa première opération.

    Le minuteur est armé à l'ajout, non sur une horloge périodique : le dernier
    lot part donc toujours, et aucun minuteur ne survit à la charge.
    """

    def __init__(self, node: "ReplicaNode", network: "SimNetwork", hooks: PropagationHooks) -> None:
        super().__init__(node, network, hooks)
        self.outbox: list[Operation] = []

    def propagate(self, op: Operation) -> int:
        if not self.outbox:
            self.hooks.schedule(self.hooks.now() + self.node.cfg.propagation_period_ms, self.flush)
        self.outbox.append(op)
        return 0

    def flush(self) -> None:
        ops, self.outbox = tuple(self.outbox), []
        sent = self.network.broadcast(self.node.node_id, BatchMessage(ops))
        self.count(sent, sent * (BATCH_HEADER_BYTES + sum(self._op_bytes(op) for op in ops)))


class AntiEntropyReplication(ReplicationManager):
    """Synchronisation périodique des préfixes de journaux entre pairs."""

    def __init__(self, node: "ReplicaNode", network: "SimNetwork", hooks: PropagationHooks) -> None:
        super().__init__(node, network, hooks)
        if node.cfg.propagation_period_ms <= 0 or node.cfg.anti_entropy_fanout <= 0:
            raise ValueError("L'anti-entropie exige une période et un fanout positifs")
        self.log = OpLog()
        self._buffer: dict[int, dict[int, Operation]] = {}
        self._sent: dict[int, set[tuple[int, int]]] = {}
        self._in_flight: dict[int, int] = {}
        self._last_request: dict[int, int] = {}
        self._session = 0
        self._armed = False
        self._arm()

    def _arm(self) -> None:
        if not self._armed and self.hooks.n_nodes > 1:
            self._armed = True
            self.hooks.schedule(self.hooks.now() + self.node.cfg.propagation_period_ms, self._round)

    def _round(self) -> None:
        self._armed = False
        if self.hooks.now() >= self.hooks.load_end() and self.hooks.pending() <= 0:
            return
        peers = [i for i in range(self.hooks.n_nodes)
                 if i != self.node.node_id and i not in self._in_flight]
        fanout = min(self.node.cfg.anti_entropy_fanout, len(peers))
        for peer in self.hooks.rng.sample(peers, fanout):
            self._session += 1
            self._in_flight[peer] = self._session
            self.network.send(self.node.node_id, peer, SyncRequest(self.log.vector(), self._session))
            self.count(1, vector_bytes(self.hooks.n_nodes))
        self._arm()

    def _remember(self, op: Operation) -> bool:
        """Mémorise même les arrivées hors ordre, puis complète le préfixe."""
        src, seq = op.op_id
        known = self.log.known.get(src, 0)
        pending = self._buffer.setdefault(src, {})
        if seq <= known or seq in pending:
            return False
        pending[seq] = op
        while self.log.known.get(src, 0) + 1 in pending:
            nxt = self.log.known.get(src, 0) + 1
            self.log.append(pending.pop(nxt))
        return True

    def propagate(self, op: Operation) -> int:
        self._remember(op)
        self._arm()
        return 0

    def _missing(self, peer: int, vector: dict[int, int]) -> tuple[Operation, ...]:
        sent = self._sent.setdefault(peer, set())
        ops = tuple(op for op in self.log.missing_for(vector) if op.op_id not in sent)
        sent.update(op.op_id for op in ops)
        return ops

    def _accept(self, ops: tuple[Operation, ...]) -> None:
        for op in ops:
            if self._remember(op):
                self.node.deliver(op)

    def on_sync(self, msg: Any, src: int) -> None:
        if isinstance(msg, SyncRequest):
            if msg.session <= self._last_request.get(src, 0):
                return
            self._last_request[src] = msg.session
            ops = self._missing(src, msg.vector)
            response = SyncResponse(self.log.vector(), ops, msg.session)
            self.network.send(self.node.node_id, src, response)
            self.count(1, vector_bytes(self.hooks.n_nodes) + sum(self._op_bytes(op) for op in ops))
        elif isinstance(msg, SyncResponse):
            if self._in_flight.get(src) != msg.session:
                return
            del self._in_flight[src]
            self._accept(msg.ops)
            ops = self._missing(src, msg.vector)
            if ops:
                self.network.send(self.node.node_id, src, SyncPush(ops))
                self.count(1, sum(self._op_bytes(op) for op in ops))
        elif isinstance(msg, SyncPush):
            self._accept(msg.ops)
        else:
            raise TypeError(type(msg).__name__)


_FAMILIES: dict[str, type[ReplicationManager]] = {
    "direct": DirectReplication,
    "batch": BatchReplication,
    "anti_entropy": AntiEntropyReplication,
}


def make_replication(node: "ReplicaNode", network: "SimNetwork", hooks: PropagationHooks) -> ReplicationManager:
    try:
        family = _FAMILIES[node.cfg.propagation]
    except KeyError:
        raise ValueError(f"propagation inconnue {node.cfg.propagation!r}") from None
    return family(node, network, hooks)
