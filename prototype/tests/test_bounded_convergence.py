from itertools import permutations
import random

import pytest

from config import Mode, SimConfig
from simulation.cluster import Cluster
from tests.test_cluster import MM, _load
from tests.test_replica_node import _pair
from tests.test_replication_regressions import operation


@pytest.mark.parametrize("mode", list(Mode))
def test_partitioned_mixed_workload_on_fifty_seeds(mode):
    for seed in range(50):
        cfg = SimConfig(n_nodes=5, jitter_ms=5.0, duplicate_rate=0.3)
        cluster = Cluster(cfg, mode, MM, seed=seed)
        cluster.partition([{0, 1}, {2, 3, 4}], 100.0, 500.0)
        _load(cluster, random.Random(seed), n_ops=150, until=700.0)
        cluster.run()
        assert cluster.pending_deliveries == 0, (mode, seed)
        assert cluster.converged(), (mode, seed)


@pytest.mark.parametrize("mode", [Mode.VECTOR, Mode.CRDT, Mode.HYBRID])
def test_all_orders_of_five_causal_versions(mode):
    ops = [
        operation(0, 1, {0: 1}, "A"),
        operation(1, 1, {1: 1}, "B"),
        operation(0, 2, {0: 2}, "C"),
        operation(1, 2, {0: 1, 1: 2}, "D"),
        operation(0, 3, {0: 3}, "E"),
    ]
    for order in permutations(ops):
        queue, nodes, _ = _pair(mode)
        for op in order:
            nodes[0].deliver(op)
            nodes[0].deliver(op)
        for op in reversed(order):
            nodes[1].deliver(op)
        queue.run()
        for node in nodes.values():
            assert {v.op_id for v in node.storage.versions("k")} == {(1, 2), (0, 3)}
        assert nodes[0].snapshot() == nodes[1].snapshot()
