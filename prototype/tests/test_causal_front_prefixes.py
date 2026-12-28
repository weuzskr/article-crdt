"""Vérifie le front causal après chaque préfixe d'une livraison bornée."""
from itertools import permutations

import pytest

from config import Mode
from tests.test_replica_node import _pair
from tests.test_replication_regressions import operation


def strictly_dominates(a, b):
    keys = a.keys() | b.keys()
    return (all(a.get(k, 0) >= b.get(k, 0) for k in keys)
            and any(a.get(k, 0) > b.get(k, 0) for k in keys))


@pytest.mark.parametrize("mode", [Mode.VECTOR, Mode.CRDT, Mode.HYBRID])
def test_front_matches_independent_maxima_at_every_prefix(mode):
    clocks = [{0: 1}, {1: 1}, {0: 2}, {0: 1, 1: 2}, {0: 3}]
    ops = [operation(origin, seq, clock, str(i))
           for i, (origin, seq, clock) in enumerate(zip(
               [0, 1, 0, 1, 0], [1, 1, 2, 2, 3], clocks))]
    clock_by_id = {op.op_id: clock for op, clock in zip(ops, clocks)}
    for order in permutations(ops):
        queue, nodes, _ = _pair(mode)
        seen = set()
        for op in order:
            nodes[0].deliver(op)
            nodes[0].deliver(op)
            queue.run()
            seen.add(op.op_id)
            expected = {a for a in seen if not any(
                strictly_dominates(clock_by_id[b], clock_by_id[a])
                for b in seen)}
            assert {v.op_id for v in nodes[0].storage.versions("k")} == expected
