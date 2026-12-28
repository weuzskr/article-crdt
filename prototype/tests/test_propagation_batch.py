import random
from config import SimConfig, Mode
from core.operation import OpKind
from simulation.cluster import Cluster
from tests.test_cluster import MM, _load


def _run(propagation, T, seed=5, n=3, **kw):
    cl = Cluster(SimConfig(n_nodes=n, propagation=propagation, propagation_period_ms=T, jitter_ms=0.0, **kw), Mode.HYBRID, MM, seed=seed)
    _load(cl, random.Random(seed), n_ops=300, until=1000.0); cl.run(); return cl


def test_batch_with_zero_period_matches_direct_final_state_and_writes():
    d, b = _run("direct", 0.0), _run("batch", 0.0)
    assert b.converged() and b.nodes[0].snapshot() == d.nodes[0].snapshot()
    assert b.per_write_metrics() == d.per_write_metrics()


def test_batch_sends_one_message_per_peer_per_flush_and_last_batch_is_sent():
    cl = Cluster(SimConfig(n_nodes=3, propagation="batch", propagation_period_ms=100.0, jitter_ms=0.0), Mode.LWW, MM, seed=1)
    for i in range(10): cl.submit(float(i), 0, OpKind.REGISTER, "o1", i)   # un seul lot
    cl.run()
    assert cl.metrics.messages == 2 and cl.converged()
    assert cl.metrics.metadata_bytes == 2 * (8 + 10 * 18)      # en-tête + 10 ops × (op_id 10 + ts 8), LWW sans VC


def test_batch_visibility_grows_with_period():
    p50 = [_run("batch", T).metrics.summary()["visibility_ms_p50"] for T in (0.0, 50.0, 200.0)]
    assert p50[0] < p50[1] < p50[2] and p50[0] < 12.0


def test_batch_through_partition_still_converges():
    cl = Cluster(SimConfig(n_nodes=4, propagation="batch", propagation_period_ms=20.0, jitter_ms=0.0), Mode.HYBRID, MM, seed=2)
    cl.partition([{0, 1}, {2, 3}], start=100.0, end=600.0)
    _load(cl, random.Random(2), n_ops=300, until=800.0); cl.run()
    assert cl.converged() and cl.pending_deliveries == 0 and cl.network.messages_held > 0


def test_unknown_propagation_is_rejected():
    import pytest
    with pytest.raises(ValueError):
        Cluster(SimConfig(propagation="gossip"), Mode.LWW, MM, seed=1)
