import random
from conflict.strategies.crdt import GCounter, PNCounter, ORSet, LWWRegister, check_lattice_properties, encoded_size


def test_pncounter_concurrent_decrements_both_count():
    a, b = PNCounter(), PNCounter()
    da = a.decrement(1); db = b.decrement(2)
    merged = PNCounter().merge(da).merge(db)
    assert merged.value() == -2
    assert merged.merge(da).value() == -2            # idempotence


def test_orset_add_wins_and_remove_absent_is_noop():
    s = ORSet()
    d_add = s.add("x", tag=(1, 1)); s = s.merge(d_add)
    d_rm_absent = ORSet().remove("y")
    assert s.merge(d_rm_absent).value() == {"x"}
    d_rm = s.remove("x")                              # observe le tag (1,1)
    d_add2 = ORSet().add("x", tag=(2, 1))             # ajout concurrent
    assert s.merge(d_rm).merge(d_add2).value() == {"x"}
    assert s.merge(d_add2).merge(d_rm).value() == {"x"}


def test_lattice_properties_hold_for_all_types():
    rng = random.Random(1)
    samples = [PNCounter().increment(i % 3, i) for i in range(6)] + \
              [ORSet().add(f"e{i}", (i, 1)) for i in range(6)] + \
              [LWWRegister().set(i, (100 + i, 0), i) for i in range(6)]
    assert check_lattice_properties(samples, rng) == []


def test_encoded_size_formulas():
    assert encoded_size(GCounter().increment(1, 1)) == 14
    assert encoded_size(ORSet().add("x", (1, 1))) == 16
