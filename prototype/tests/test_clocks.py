from core.clocks import VectorClock, Ordering, PhysicalClock, HybridLogicalClock


def test_vector_clock_concurrent_and_causal():
    a, b = VectorClock(), VectorClock()
    a.increment(1); b.increment(2)
    assert a.compare(b) == Ordering.CONCURRENT
    c = a.copy(); c.merge(b); c.increment(1)
    assert a.compare(c) == Ordering.BEFORE and c.compare(a) == Ordering.AFTER
    assert a.compare(a.copy()) == Ordering.EQUAL
    assert c.score() == 3 and c.entries() == {1: 2, 2: 1}


def test_hlc_receive_rule_preserves_causality():
    t = [1000.0]
    phys = PhysicalClock(lambda: t[0], drift_ms=-50.0)   # horloge en retard
    hlc = HybridLogicalClock(phys)
    sent = hlc.receive((1200, 3))                        # message venant du futur
    assert sent > (1200, 3)
    assert hlc.tick() > sent


def test_physical_clock_applies_drift():
    assert PhysicalClock(lambda: 100.0, drift_ms=50.0).now_ms() == 150.0
