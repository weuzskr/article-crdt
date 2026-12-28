import random
from config import SimConfig, Mode
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.operation import OpKind
from core.replica_node import ReplicaNode
from simulation.events import EventQueue
from simulation.simnet import SimNetwork
from simulation.metrics import Metrics


def _pair(mode, drifts=(0.0, 0.0)):
    cfg = SimConfig(n_nodes=2, latency_ms=10.0, jitter_ms=0.0)
    mm = MetadataManager({"cnt": KeyMetadata(DataType.COUNTER)}, default=KeyMetadata(DataType.OPAQUE))
    q = EventQueue(); m = Metrics(); nodes = {}
    net = SimNetwork(cfg, random.Random(0), q, deliver=lambda dst, op, src: nodes[dst].deliver(op))
    for i in (0, 1):
        nodes[i] = ReplicaNode(i, cfg, mode, mm, q, net, m, sim_now=lambda: q.now, drift_ms=drifts[i])
    return q, nodes, m


def test_unknown_key_is_applied_without_conflict():
    q, nodes, m = _pair(Mode.HYBRID)
    q.schedule(0.0, lambda: nodes[0].submit(OpKind.REGISTER, "k", "v"))
    q.run()
    assert nodes[1].snapshot() == nodes[0].snapshot()
    assert m.applied == 1 and m.conflicts_detected == 0 and nodes[1].storage.siblings("k") == []


def test_fifo_service_time_delays_processing():
    q, nodes, m = _pair(Mode.HYBRID)
    for i in range(3):
        q.schedule(0.0, lambda: nodes[0].submit(OpKind.REGISTER, "k", 1))
    q.run()
    assert nodes[0].busy_until == 3 * SimConfig().service_us["local_write"] / 1000


def test_concurrent_counter_decrements_lose_in_lww_and_merge_in_hybrid():
    for mode, expected in ((Mode.LWW, 4), (Mode.HYBRID, 3)):
        q, nodes, m = _pair(mode)
        q.schedule(0.0, lambda: nodes[0].submit(OpKind.COUNTER_DELTA, "cnt", 5))     # init
        q.schedule(50.0, lambda: nodes[0].submit(OpKind.COUNTER_DELTA, "cnt", -1))
        q.schedule(50.0, lambda: nodes[1].submit(OpKind.COUNTER_DELTA, "cnt", -1))
        q.run()
        assert nodes[0].snapshot() == nodes[1].snapshot()
        assert nodes[0].read("cnt") == expected


def test_selection_and_processing_costs_are_recorded():
    q, nodes, m = _pair(Mode.HYBRID)
    q.schedule(0.0, lambda: nodes[0].submit(OpKind.REGISTER, "k", 1))
    q.schedule(50.0, lambda: nodes[0].submit(OpKind.REGISTER, "k", 2))
    q.schedule(50.0, lambda: nodes[1].submit(OpKind.REGISTER, "k", 3))
    q.run()
    assert m.conflicts_detected >= 1
    assert len(m.selection_ns) == m.conflicts_detected and all(v > 0 for v in m.selection_ns)
    assert len(m.cpu_local_write_ns) == 3 and len(m.cpu_apply_ns) >= 1
    s = m.summary()
    assert s["selection_ns_p50"] > 0 and s["cpu_local_write_ns_p50"] > 0 and s["cpu_apply_ns_p50"] > 0


def test_lww_converges_on_timestamp_tie_with_causal_order():
    # X=(0,1) écrit sur le nœud 1 à t=0 ; le nœud 0 (horloge en retard de 10 ms)
    # écrit Y=(0,1) à t=10,5 après avoir reçu X : même horodatage, Y causalement après X.
    for a, b in ((0, 1), (1, 0)):
        drifts = [0.0, 0.0]; drifts[a] = -10.0
        q, nodes, m = _pair(Mode.LWW, drifts=tuple(drifts))
        q.schedule(0.0, lambda: nodes[b].submit(OpKind.REGISTER, "k", "X"))
        q.schedule(10.5, lambda: nodes[a].submit(OpKind.REGISTER, "k", "Y"))
        q.run()
        assert nodes[0].storage.get("k").timestamp == nodes[1].storage.get("k").timestamp
        assert nodes[0].snapshot() == nodes[1].snapshot(), (a, b)


def test_duplicate_delivery_is_ignored_before_processing():
    q, nodes, m = _pair(Mode.HYBRID)
    q.schedule(0.0, lambda: nodes[0].submit(OpKind.REGISTER, "k", "v"))
    q.run()
    op = nodes[0].last_op
    hlc_before = nodes[1].hlc.value()
    change_before = m.last_state_change_ms
    nodes[1].deliver(op); q.run()
    assert m.duplicates == 1 and len(nodes[1].inbox) == 0
    assert nodes[1].hlc.value() == hlc_before
    assert m.last_state_change_ms == change_before
