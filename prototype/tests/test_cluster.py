import random
from config import SimConfig, Mode
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.operation import OpKind
from simulation.cluster import Cluster

MM = MetadataManager({f"c{i}": KeyMetadata(DataType.COUNTER) for i in range(5)} |
                     {f"s{i}": KeyMetadata(DataType.SET) for i in range(5)} |
                     {f"r{i}": KeyMetadata(DataType.RESERVATION, business_rule="loyalty_first") for i in range(3)} |
                     {f"t{i}": KeyMetadata(DataType.OPAQUE, causality_required=False) for i in range(3)},
                     default=KeyMetadata(DataType.OPAQUE))


def _load(cl, rng, n_ops=400, until=2000.0):
    keys = ([f"c{i}" for i in range(5)] + [f"s{i}" for i in range(5)] + [f"o{i}" for i in range(10)]
            + [f"r{i}" for i in range(3)] + [f"t{i}" for i in range(3)])
    for _ in range(n_ops):
        k = rng.choice(keys); node = rng.randrange(cl.cfg.n_nodes); t = rng.uniform(0, until)
        if k[0] == "c": cl.submit(t, node, OpKind.COUNTER_DELTA, k, rng.choice([-1, 1]))
        elif k[0] == "s": cl.submit(t, node, rng.choice([OpKind.SET_ADD, OpKind.SET_REMOVE]), k, rng.randrange(4))
        elif k[0] == "r": cl.submit(t, node, OpKind.RESERVATION, k, {"client": f"c{rng.randrange(9)}", "loyalty": rng.random() < 0.5, "booked_at": None})
        else: cl.submit(t, node, OpKind.REGISTER, k, rng.randrange(100))


def test_all_modes_converge_with_partition_and_duplicates():
    for mode in Mode:
        cfg = SimConfig(n_nodes=8, duplicate_rate=0.2, jitter_ms=2.0)
        cl = Cluster(cfg, mode, MM, seed=7)
        cl.partition([{0, 1, 2, 3}, {4, 5, 6, 7}], start=500.0, end=1500.0)
        _load(cl, random.Random(7))
        cl.run()
        assert cl.converged(), mode
        assert cl.metrics.conflicts_true > 0


def test_duplicates_do_not_change_final_state():
    snaps = []
    for dup in (0.0, 1.0):
        cl = Cluster(SimConfig(n_nodes=3, duplicate_rate=dup, jitter_ms=0.0), Mode.HYBRID, MM, seed=3)
        _load(cl, random.Random(3)); cl.run()
        snaps.append(cl.nodes[0].snapshot())
    assert snaps[0] == snaps[1]


def test_lww_shows_causal_inversions_under_drift_and_hybrid_none():
    results = {}
    for mode in (Mode.LWW, Mode.HYBRID):
        cl = Cluster(SimConfig(n_nodes=3, clock_drift_ms=50.0), mode, MM, seed=11)
        _load(cl, random.Random(11), n_ops=2000); cl.run()
        results[mode] = (cl.metrics.causal_inversions, cl.metrics.silent_loss, cl.metrics.metadata_bytes)
    assert results[Mode.LWW][0] > 0 and results[Mode.HYBRID][0] == 0
    assert results[Mode.LWW][1] > 0 and results[Mode.HYBRID][1] == 0
    assert results[Mode.LWW][2] < results[Mode.HYBRID][2]


def test_per_write_accounting_partitions_conflicted_writes():
    for mode in Mode:
        cl = Cluster(SimConfig(n_nodes=3, clock_drift_ms=50.0), mode, MM, seed=5)
        _load(cl, random.Random(5), n_ops=1500); cl.run()
        assert cl.converged()
        pw = cl.per_write_metrics()
        fates = pw["w_merged"] + pw["w_exposed"] + pw["w_signaled"] + pw["w_incorporated"] + pw["w_lost"] + pw["w_tolerated"]
        assert fates == pw["w_conflicted"] <= pw["w_total"] == cl.metrics.writes, mode
        if mode is Mode.LWW:
            assert pw["w_lost"] > 0 and pw["w_signaled"] == 0 and pw["w_inverted"] > 0
        if mode in (Mode.VECTOR, Mode.CRDT):
            # les siblings internes ne sont pas exposés à l'application : perdus
            assert pw["w_lost"] > 0 and pw["w_signaled"] == 0 and pw["w_inverted"] == 0
        if mode is Mode.HYBRID:
            assert pw["w_lost"] == 0 and pw["w_tolerated"] > 0 and pw["w_signaled"] > 0 and pw["w_inverted"] == 0


def test_lost_decrement_stays_lost_even_if_key_is_rewritten_later():
    # Stock 5 ; deux décréments concurrents ; puis un troisième décrément sur le
    # nœud 0. En LWW le décrément du nœud 1 est écarté et jamais incorporé :
    # il doit rester compté comme perdu (pas « supplanté » par la réécriture).
    mm = MetadataManager({"stock": KeyMetadata(DataType.COUNTER)}, default=KeyMetadata(DataType.OPAQUE))
    cl = Cluster(SimConfig(n_nodes=2, jitter_ms=0.0, clock_drift_ms=0.0), Mode.LWW, mm, seed=1)
    cl.submit(0.0, 0, OpKind.COUNTER_DELTA, "stock", 5)
    cl.submit(50.0, 0, OpKind.COUNTER_DELTA, "stock", -1)
    cl.submit(50.0, 1, OpKind.COUNTER_DELTA, "stock", -1)
    cl.submit(100.0, 0, OpKind.COUNTER_DELTA, "stock", -1)
    cl.run()
    assert cl.converged() and cl.nodes[0].read("stock") == 3      # la vraie valeur serait 2
    pw = cl.per_write_metrics()
    assert pw["w_conflicted"] == 2 and pw["w_lost"] == 1 and pw["w_incorporated"] == 1
    hyb = Cluster(SimConfig(n_nodes=2, jitter_ms=0.0, clock_drift_ms=0.0), Mode.HYBRID, mm, seed=1)
    for args in ((0.0, 0, 5), (50.0, 0, -1), (50.0, 1, -1), (100.0, 0, -1)):
        hyb.submit(args[0], args[1], OpKind.COUNTER_DELTA, "stock", args[2])
    hyb.run()
    assert hyb.nodes[0].read("stock") == 2 and hyb.per_write_metrics()["w_lost"] == 0


def test_cluster_routes_batch_and_sync_messages():
    from replication.messages import BatchMessage, SyncRequest
    cl = Cluster(SimConfig(n_nodes=2, jitter_ms=0.0), Mode.HYBRID, MM, seed=1)
    cl.submit(0.0, 0, OpKind.REGISTER, "o1", 1); cl.submit(0.0, 0, OpKind.REGISTER, "o2", 2)
    cl.run()
    before = cl.metrics.deliveries
    cl._deliver(1, BatchMessage(ops=(cl.nodes[0].last_op,)), src=0)
    assert cl.metrics.deliveries == before + 1          # déjà vue : comptée en livraison, dédoublonnée ensuite
    called = []
    cl.nodes[1].replication.on_sync = lambda msg, src: called.append((msg, src))
    cl._deliver(1, SyncRequest(vector={}), src=0)
    assert called == [(SyncRequest(vector={}), 0)]
