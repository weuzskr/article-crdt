import random
from config import SimConfig, Mode
from core.operation import OpKind
from simulation.cluster import Cluster
from tests.test_cluster import MM, _load


def _cl(T, n=3, seed=4, fanout=1, mode=Mode.HYBRID, dup=0.0):
    return Cluster(SimConfig(n_nodes=n, propagation="anti_entropy", propagation_period_ms=T, anti_entropy_fanout=fanout, jitter_ms=0.0, duplicate_rate=dup), mode, MM, seed=seed)


def test_anti_entropy_converges_and_stops():
    cl = _cl(200.0); _load(cl, random.Random(4), n_ops=300, until=1000.0); cl.run()
    assert cl.converged() and cl.pending_deliveries == 0
    assert cl.makespan_ms < 1000.0 + 20 * 200.0          # les rondes s'arrêtent


def test_anti_entropy_rounds_stop_after_full_delivery():
    cl = _cl(5000.0); cl.submit(0.0, 0, OpKind.REGISTER, "o1", 1); cl.run()
    assert cl.converged() and cl.makespan_ms < 3 * 5000.0 + 100.0


def test_visibility_grows_with_period_and_no_op_is_sent_twice_to_a_peer():
    p50 = []
    for T in (10.0, 50.0, 200.0):
        cl = _cl(T); _load(cl, random.Random(4), n_ops=300, until=1000.0); cl.run()
        p50.append(cl.metrics.summary()["visibility_ms_p50"]); assert cl.metrics.duplicates == 0
    assert p50[0] < p50[1] < p50[2]


def test_one_session_in_flight_per_peer_when_period_below_rtt():
    cl = _cl(10.0, n=2); cl.submit(0.0, 0, OpKind.REGISTER, "o1", 1); cl.submit(0.0, 1, OpKind.REGISTER, "o2", 1); cl.run()
    # 2 nœuds, 1 pair chacun : jamais deux demandes vers le même pair sans réponse entre elles
    assert cl.metrics.duplicates == 0 and cl.converged()


def test_fanout_is_capped_at_n_minus_one():
    cl = _cl(100.0, n=3, fanout=10); cl.submit(0.0, 0, OpKind.REGISTER, "o1", 1); cl.run()
    assert cl.converged() and cl.metrics.duplicates == 0


def test_messages_and_bytes_count_vectors():
    cl = _cl(100.0, n=2, mode=Mode.LWW); cl.submit(0.0, 0, OpKind.REGISTER, "o1", 1); cl.run()
    # première ronde du nœud 0 ou 1 : demande (16 octets) + réponse (16 + 18) [+ push éventuel]
    assert cl.metrics.messages >= 2 and cl.metrics.metadata_bytes >= 16 + 16 + 18
