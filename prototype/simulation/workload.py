"""Charge de travail synthétique inspirée de YCSB (spec, section 5.9)."""
from __future__ import annotations

import bisect
import random
from typing import Any, NamedTuple

from config import SimConfig
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.operation import OpKind


class ZipfSampler:
    """Loi de Zipf sur {0..n-1} (rang 0 le plus fréquent), table cumulative + bissection."""

    def __init__(self, n: int, theta: float, rng: random.Random) -> None:
        self.rng = rng
        weights = [1.0 / ((i + 1) ** theta) for i in range(n)]
        total = sum(weights)
        acc = 0.0
        self._cdf: list[float] = []
        for w in weights:
            acc += w / total
            self._cdf.append(acc)
        self._cdf[-1] = 1.0

    def sample(self) -> int:
        return bisect.bisect_left(self._cdf, self.rng.random())


def key_name(i: int) -> str:
    return f"k{i}"


def build_metadata(cfg: SimConfig, rng: random.Random, hot_counters: bool = False) -> MetadataManager:
    """Attribution des types aux clés : aléatoire uniforme (référence) ou, avec
    `hot_counters`, compteurs placés sur les premiers rangs (analyse de sensibilité)."""
    n = cfg.n_keys
    n_crdt = int(round(cfg.frac_crdt * n))
    n_counter = n_crdt // 2
    n_set = n_crdt - n_counter
    n_business = int(round(cfg.frac_business * n))
    n_opaque = n - n_crdt - n_business
    n_tolerant = int(round(cfg.frac_loss_tolerant * n_opaque))

    labels: list[KeyMetadata] = (
        [KeyMetadata(DataType.COUNTER)] * n_counter
        + [KeyMetadata(DataType.SET)] * n_set
        + [KeyMetadata(DataType.RESERVATION, business_rule="loyalty_first")] * n_business
        + [KeyMetadata(DataType.OPAQUE, causality_required=False)] * n_tolerant
        + [KeyMetadata(DataType.OPAQUE)] * (n_opaque - n_tolerant)
    )
    if hot_counters:
        head, tail = labels[:n_counter], labels[n_counter:]
        rng.shuffle(tail)
        labels = head + tail
    else:
        rng.shuffle(labels)
    table = {key_name(i): md for i, md in enumerate(labels)}
    return MetadataManager(table, default=KeyMetadata(DataType.OPAQUE))


class ClientOp(NamedTuple):
    at_ms: float
    node: int
    kind: OpKind | None      # None = lecture
    key: str
    payload: Any


def _op_for(md: KeyMetadata, rng: random.Random) -> tuple[OpKind, Any]:
    if md.data_type is DataType.COUNTER:
        return OpKind.COUNTER_DELTA, rng.choice([-1, 1])
    if md.data_type is DataType.SET:
        return rng.choice([OpKind.SET_ADD, OpKind.SET_REMOVE]), rng.randrange(16)
    if md.data_type is DataType.RESERVATION:
        return OpKind.RESERVATION, {"client": f"c{rng.randrange(1000)}", "loyalty": rng.random() < 0.5, "booked_at": None}
    return OpKind.REGISTER, rng.randrange(10 ** 6)


def generate(cfg: SimConfig, metadata: MetadataManager, rng: random.Random, n_nodes: int) -> list[ClientOp]:
    sampler = ZipfSampler(cfg.n_keys, cfg.zipf_theta, rng)
    ops: list[ClientOp] = []
    total = n_nodes * cfg.ops_per_node
    for i in range(total):
        node = i % n_nodes
        at = (i // n_nodes) * cfg.inter_arrival_ms
        key = key_name(sampler.sample())
        if rng.random() < cfg.read_ratio:
            ops.append(ClientOp(at, node, None, key, None))
            continue
        kind, payload = _op_for(metadata.get(key), rng)
        ops.append(ClientOp(at, node, kind, key, payload))
    return ops


def apply(cluster, ops: list[ClientOp]) -> None:
    for o in ops:
        if o.kind is None:
            cluster.metrics.reads += 1
            continue
        cluster.submit(o.at_ms, o.node, o.kind, o.key, o.payload)
