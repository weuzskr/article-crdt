import random
from config import SimConfig, Mode
from core.operation import OpKind
from simulation.cluster import Cluster
from tests.test_cluster import MM


def test_direct_visibility_is_one_latency():
    cl = Cluster(SimConfig(n_nodes=3, jitter_ms=0.0), Mode.HYBRID, MM, seed=1)
    for i in range(20):
        cl.submit(float(i), i % 3, OpKind.REGISTER, f"o{i % 5}", i)
    cl.run()
    s = cl.metrics.summary()
    assert len(cl.metrics.visibility_ms) == 20
    assert abs(s["visibility_ms_p50"] - 10.0) < 0.2 and abs(s["visibility_ms_p95"] - 10.0) < 0.2
    assert s["messages_per_write"] == 2.0
    assert s["metadata_bytes_per_write"] == cl.metrics.metadata_bytes / 20


def test_pending_deliveries_returns_to_zero_and_load_end_is_last_submit():
    cl = Cluster(SimConfig(n_nodes=3, jitter_ms=0.0), Mode.LWW, MM, seed=1)
    cl.submit(5.0, 0, OpKind.REGISTER, "o1", 1); cl.submit(12.5, 1, OpKind.REGISTER, "o1", 2)
    assert cl.load_end_ms == 12.5
    cl.run()
    assert cl.pending_deliveries == 0


def test_summary_places_visibility_before_cpu_columns():
    cl = Cluster(SimConfig(n_nodes=2, jitter_ms=0.0), Mode.LWW, MM, seed=1)
    cl.submit(0.0, 0, OpKind.REGISTER, "o1", 1); cl.run()
    keys = list(cl.metrics.summary().keys())
    assert keys.index("visibility_ms_p95") < keys.index("cpu_lww_ns_p50")
