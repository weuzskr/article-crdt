import random
from core.storage import Version
from core.clocks import VectorClock
from conflict.strategies.lww import resolve_lww
from conflict.strategies.vector import resolve_vector
from conflict.strategies.business import RULES, check_commutativity


def _v(val, ts, node, vc=None):
    return Version(val, ts, vc, (node, 1), node, VectorClock())


def test_lww_ties_broken_by_node_independently_of_order():
    a, b = _v("a", (100, 0), 2), _v("b", (100, 0), 1)
    assert resolve_lww(a, b)[0] is b and resolve_lww(b, a)[0] is b


def test_vector_uses_dominance_then_score():
    va, vb = VectorClock(), VectorClock()
    va.increment(1); va.increment(1); vb.increment(2)
    a, b = _v("a", (0, 0), 1, va), _v("b", (0, 0), 2, vb)
    assert resolve_vector(a, b)[0] is a and resolve_vector(b, a)[0] is a
    vc = va.copy(); vc.merge(vb); c = _v("c", (0, 0), 2, vc)
    assert resolve_vector(a, c)[0] is c


def test_loyalty_first_is_commutative_and_prefers_member():
    rule = RULES["loyalty_first"]
    m = _v({"client": "m", "loyalty": True, "booked_at": (200, 0)}, (200, 0), 1)
    n = _v({"client": "n", "loyalty": False, "booked_at": (100, 0)}, (100, 0), 2)
    assert rule(m, n, {})[0] is m and rule(n, m, {})[0] is m
    samples = [_v({"client": str(i), "loyalty": i % 2 == 0, "booked_at": (100 + i % 3, 0)}, (100 + i, 0), i) for i in range(8)]
    assert check_commutativity(rule, samples, random.Random(0)) == []
