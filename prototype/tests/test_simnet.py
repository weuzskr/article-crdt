import random
from config import SimConfig
from simulation.events import EventQueue
from simulation.simnet import SimNetwork


def _net(duplicate_rate=0.0, jitter=0.0):
    q = EventQueue(); log = []
    cfg = SimConfig(n_nodes=3, latency_ms=10.0, jitter_ms=jitter, duplicate_rate=duplicate_rate)
    net = SimNetwork(cfg, random.Random(0), q, deliver=lambda dst, op, src: log.append((q.now, dst, op)))
    return q, net, log


def test_broadcast_delivers_to_all_peers_after_latency():
    q, net, log = _net()
    q.schedule(5.0, lambda: net.broadcast(0, "op"))
    q.run()
    assert sorted((t, d) for t, d, _ in log) == [(15.0, 1), (15.0, 2)]


def test_partition_holds_then_releases_messages():
    q, net, log = _net()
    net.partition([{0, 1}, {2}], start=0.0, end=100.0)
    q.schedule(10.0, lambda: net.broadcast(0, "op"))
    q.run()
    assert [(t, d) for t, d, _ in log] == [(20.0, 1), (110.0, 2)]
    assert net.messages_held == 1


def test_duplicates_are_extra_deliveries():
    q, net, log = _net(duplicate_rate=1.0)
    q.schedule(0.0, lambda: net.broadcast(0, "op"))
    q.run()
    assert len(log) == 4


def test_deliver_callback_receives_source():
    seen = []
    cfg = SimConfig(n_nodes=3, jitter_ms=0.0)
    q = EventQueue()
    net = SimNetwork(cfg, random.Random(1), q, lambda dst, msg, src: seen.append((dst, msg, src)))
    net.send(1, 2, "m"); q.run()
    assert seen == [(2, "m", 1)]
