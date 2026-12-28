"""Scénarios d'évaluation (section VII de l'article)."""
from __future__ import annotations

import random
from dataclasses import dataclass, replace
from typing import Callable

from config import Mode, SimConfig
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.operation import OpKind
from simulation.cluster import Cluster
from simulation.workload import ClientOp, build_metadata, generate, key_name

QUICK_DIVISOR = 10
REFERENCE_OPS_TOTAL_AT_3 = 100_000


@dataclass
class Scenario:
    name: str
    cfg: SimConfig
    n_nodes: int
    partition: tuple[list[set[int]], float, float] | None
    convergence_since: str                       # "last_write" | "partition_end"
    build_metadata: Callable[[SimConfig, random.Random], MetadataManager]
    build_ops: Callable[[SimConfig, MetadataManager, random.Random, int], list[ClientOp]]


def _ops_per_node(quick: bool) -> int:
    per_node = -(-REFERENCE_OPS_TOTAL_AT_3 // 3)
    return per_node // QUICK_DIVISOR if quick else per_node


def reference(n_nodes: int, quick: bool = False, **overrides) -> Scenario:
    cfg = SimConfig(n_nodes=n_nodes, ops_per_node=_ops_per_node(quick), **overrides)
    return Scenario("reference", cfg, n_nodes, None, "last_write", build_metadata, generate)


def scale(n_nodes: int, quick: bool = False) -> Scenario:
    sc = reference(n_nodes, quick)
    sc.name = "scale"
    return sc


def _mono_type(name: str, data_type: DataType, quick: bool) -> Scenario:
    n_keys = 100
    per_node = 3334 // QUICK_DIVISOR if quick else 3334
    cfg = SimConfig(n_nodes=3, n_keys=n_keys, ops_per_node=per_node)

    def md(cfg: SimConfig, rng: random.Random) -> MetadataManager:
        return MetadataManager({key_name(i): KeyMetadata(data_type) for i in range(cfg.n_keys)},
                               default=KeyMetadata(DataType.OPAQUE))

    return Scenario(name, cfg, 3, None, "last_write", md, generate)


def s1_counter(quick: bool = False) -> Scenario:
    return _mono_type("s1", DataType.COUNTER, quick)


def s2_register(quick: bool = False) -> Scenario:
    return _mono_type("s2", DataType.OPAQUE, quick)


def s3_set(quick: bool = False) -> Scenario:
    return _mono_type("s3", DataType.SET, quick)


def s4_reservation(quick: bool = False) -> Scenario:
    """1 000 instances (100 en mode rapide) : deux réservations simultanées sur
    la dernière place, depuis deux nœuds, l'une par un membre fidélité."""
    n_inst = 100 if quick else 1000
    cfg = SimConfig(n_nodes=3, n_keys=n_inst, ops_per_node=0)

    def md(cfg: SimConfig, rng: random.Random) -> MetadataManager:
        return MetadataManager({key_name(i): KeyMetadata(DataType.RESERVATION, business_rule="loyalty_first")
                                for i in range(n_inst)}, default=KeyMetadata(DataType.OPAQUE))

    def ops(cfg: SimConfig, metadata: MetadataManager, rng: random.Random, n_nodes: int) -> list[ClientOp]:
        out: list[ClientOp] = []
        for i in range(n_inst):
            t = 50.0 * i
            a, b = rng.sample(range(n_nodes), 2)
            loyal_first = rng.random() < 0.5
            out.append(ClientOp(t, a, OpKind.RESERVATION, key_name(i),
                                {"client": f"m{i}", "loyalty": loyal_first, "booked_at": None}))
            out.append(ClientOp(t + rng.uniform(0.0, 5.0), b, OpKind.RESERVATION, key_name(i),
                                {"client": f"n{i}", "loyalty": not loyal_first, "booked_at": None}))
        return out

    return Scenario("s4", cfg, 3, None, "last_write", md, ops)


def s5_partition(quick: bool = False) -> Scenario:
    """5 nœuds, charge de référence étalée (1 op/ms par nœud, soit 33,3 s de charge
    au volume complet), partition {0,1,2} / {3,4} de 5 s à 30 s (3,3 s de charge et
    partition 0,5–3 s en mode rapide). La partition est vérifiée comme
    strictement incluse dans la durée de la charge."""
    sc = reference(5, quick, inter_arrival_ms=1.0)
    sc.name = "s5"
    load_ms = sc.cfg.ops_per_node * sc.cfg.inter_arrival_ms
    start, end = (500.0, 3_000.0) if quick else (5_000.0, 30_000.0)
    assert start < end <= load_ms, f"partition [{start}, {end}) hors de la charge ({load_ms} ms)"
    sc.partition = ([{0, 1, 2}, {3, 4}], start, end)
    sc.convergence_since = "partition_end"
    return sc


SCENARIOS: dict[str, Callable[..., Scenario]] = {
    "reference": lambda quick, n=3: reference(n, quick),
    "scale": lambda quick, n=3: scale(n, quick),
    "s1": lambda quick, n=3: s1_counter(quick),
    "s2": lambda quick, n=3: s2_register(quick),
    "s3": lambda quick, n=3: s3_set(quick),
    "s4": lambda quick, n=3: s4_reservation(quick),
    "s5": lambda quick, n=3: s5_partition(quick),
}


def semantic_correctness(cluster: Cluster, scenario: Scenario) -> float | None:
    """S4 : proportion de clés dont la valeur finale, sur toutes les répliques,
    est la réservation du membre fidélité. Non applicable (None) en mode CRDT-pur,
    où la clé est traitée comme un registre opaque sans règle."""
    if scenario.name != "s4":
        return None
    if cluster.mode is Mode.CRDT:
        return None
    keys = [key_name(i) for i in range(scenario.cfg.n_keys)]
    ok = 0
    for k in keys:
        vals = [n.read(k) for n in cluster.nodes.values()]
        if all(v is not None and v.get("loyalty") for v in vals):
            ok += 1
    return ok / len(keys)
