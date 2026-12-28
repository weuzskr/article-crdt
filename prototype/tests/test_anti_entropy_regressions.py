import random

import pytest

from config import Mode, SimConfig
from simulation.cluster import Cluster
from tests.test_cluster import MM, _load


@pytest.mark.parametrize("mode", list(Mode))
@pytest.mark.parametrize("seed", [2, 17, 41])
def test_partition_and_duplicate_messages_converge(mode, seed):
    for propagation in ("direct", "anti_entropy"):
        cfg = SimConfig(n_nodes=5, propagation=propagation,
                        propagation_period_ms=25.0, anti_entropy_fanout=2,
                        duplicate_rate=0.3)
        cluster = Cluster(cfg, mode, MM, seed=seed)
        cluster.partition([{0, 1}, {2, 3, 4}], start=100.0, end=500.0)
        _load(cluster, random.Random(seed), n_ops=150, until=700.0)
        cluster.run()
        assert cluster.pending_deliveries == 0
        assert cluster.converged()


@pytest.mark.parametrize("seed", [2, 17, 41])
def test_counter_deltas_are_preserved_after_partition(seed):
    cfg = SimConfig(n_nodes=5, propagation="anti_entropy",
                    propagation_period_ms=20.0, anti_entropy_fanout=1,
                    duplicate_rate=0.3)
    cluster = Cluster(cfg, Mode.HYBRID, MM, seed=seed)
    cluster.partition([{0, 1}, {2, 3, 4}], start=10.0, end=200.0)
    from core.operation import OpKind
    rng = random.Random(seed)
    deltas = [rng.choice([-3, -1, 1, 2]) for _ in range(50)]
    for i, delta in enumerate(deltas):
        cluster.submit(float(i * 4), i % 5, OpKind.COUNTER_DELTA, "c0", delta)
    cluster.run()
    assert cluster.pending_deliveries == 0
    assert cluster.converged()
    assert all(node.read("c0") == sum(deltas) for node in cluster.nodes.values())
