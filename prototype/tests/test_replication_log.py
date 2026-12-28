import pytest
from core.clocks import VectorClock
from core.operation import Operation, OpKind
from replication.log import OpLog


def op(src, seq):
    return Operation("k", OpKind.REGISTER, seq, (seq, 0), None, src, (src, seq), VectorClock())


def test_append_in_order_advances_known_and_missing_is_sorted():
    log = OpLog()
    for o in (op(1, 1), op(0, 1), op(1, 2)): log.append(o)
    assert log.vector() == {0: 1, 1: 2}
    assert [o.op_id for o in log.missing_for({1: 1})] == [(0, 1), (1, 2)]
    assert log.missing_for({0: 1, 1: 2}) == ()


def test_prefix_invariant_is_asserted():
    log = OpLog(); log.append(op(0, 1))
    with pytest.raises(AssertionError):
        log.append(op(0, 3))
