from itertools import permutations, product

import pytest

from config import Mode
from conflict.detector import ConflictDetector, Decision, DetectionMode
from conflict.strategies.business import loyalty_first
from conflict.strategies.crdt import ORSet, PNCounter
from conflict.strategies.lww import resolve_lww
from conflict.strategies.vector import resolve_vector
from core.clocks import VectorClock
from core.metadata import DataType, KeyMetadata
from core.operation import Operation, OpKind
from core.storage import Version
from tests.test_replica_node import _pair


def operation(origin, sequence, clock, payload, key="k", kind=OpKind.REGISTER):
    vc = VectorClock(clock)
    return Operation(key, kind, payload, (10, 0), vc, origin, (origin, sequence), vc.copy())


@pytest.mark.parametrize("mode", [Mode.VECTOR, Mode.CRDT, Mode.HYBRID])
def test_late_ancestor_and_duplicate_preserve_concurrent_front(mode):
    ancestor = operation(0, 1, {0: 1}, "ancestor")
    descendant = operation(0, 2, {0: 2}, "descendant")
    concurrent = operation(2, 1, {2: 1}, "concurrent")
    for order in permutations((ancestor, descendant, concurrent)):
        q, nodes, metrics = _pair(mode)
        for op in order:
            nodes[0].deliver(op)
            nodes[0].deliver(op)
        for op in reversed(order):
            nodes[1].deliver(op)
        q.run()
        expected = {descendant.op_id, concurrent.op_id}
        for node in nodes.values():
            assert {v.op_id for v in node.storage.versions("k")} == expected
            assert node.storage.get("k").op_id == descendant.op_id
        assert metrics.duplicates == 3


@pytest.mark.parametrize("mode", [Mode.CRDT, Mode.HYBRID])
def test_counter_merges_late_causal_deltas_and_replays(mode):
    counter = PNCounter()
    init = counter.increment(0, 5)
    first = counter.decrement(0, 1)
    second = PNCounter().decrement(1, 1)
    deltas = ((0, 1, {0: 1}, init), (0, 2, {0: 2}, first), (1, 1, {0: 1, 1: 1}, second))
    ops = [operation(*delta, key="cnt", kind=OpKind.COUNTER_DELTA) for delta in deltas]
    for order in permutations(ops):
        q, nodes, metrics = _pair(mode)
        for op in (*order, order[0]):
            nodes[0].deliver(op)
        for op in reversed(order):
            nodes[1].deliver(op)
        q.run()
        assert [node.read("cnt") for node in nodes.values()] == [3, 3]
        assert nodes[0].snapshot() == nodes[1].snapshot()
        assert metrics.duplicates == 1


def test_orset_remove_before_observed_add_and_concurrent_add():
    state = ORSet()
    old_add = state.add("item", (0, 1))
    remove = state.remove("item")
    new_add = ORSet().add("item", (1, 1))
    assert remove.merge(old_add).value() == set()
    for order in permutations((old_add, remove, new_add)):
        assert order[0].merge(order[1]).merge(order[2]).merge(remove).value() == {"item"}


@pytest.mark.parametrize("strategy", [resolve_lww, resolve_vector, loyalty_first])
def test_arbitration_is_order_independent_even_on_same_origin_ties(strategy):
    def winner(a, b):
        args = ({},) if strategy is loyalty_first else ()
        return strategy(a, b, *args)[0]

    versions = [Version({"loyalty": True}, (10, 0), VectorClock({i: 1}),
                        (i, seq), i, VectorClock())
                for i, seq in ((0, 1), (0, 2), (1, 1))]
    for a, b, c in product(versions, repeat=3):
        assert winner(a, b).op_id == winner(b, a).op_id
        assert winner(winner(a, b), c).op_id == winner(a, winner(b, c)).op_id


def test_timestamp_detector_uses_same_final_tie_breaker_as_lww():
    op = operation(0, 2, {0: 2}, "new")
    v = Version("old", op.timestamp, None, (0, 1), 0, VectorClock())
    assert ConflictDetector(DetectionMode.TIMESTAMP).detect(v, op) is Decision.APPLY


def test_origin_ignores_looped_back_operation():
    q, nodes, metrics = _pair(Mode.HYBRID)
    nodes[0].submit(OpKind.COUNTER_DELTA, "cnt", 2)
    q.run()
    nodes[0].deliver(nodes[0].last_op)
    q.run()
    assert nodes[0].read("cnt") == 2
    assert metrics.duplicates == 1


def test_business_policy_requires_a_vector_register():
    with pytest.raises(ValueError):
        KeyMetadata(DataType.COUNTER, business_rule="loyalty_first")
    with pytest.raises(ValueError):
        KeyMetadata(DataType.RESERVATION, business_rule="loyalty_first", causality_required=False)
