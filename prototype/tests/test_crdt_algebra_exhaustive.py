"""Lois de fusion sur de petits espaces finis explicitement énumérés."""
from itertools import combinations, product

import pytest

from conflict.strategies.crdt import GCounter, PNCounter, ORSet, LWWRegister


def subsets(items):
    return [set(c) for size in range(len(items) + 1)
            for c in combinations(items, size)]


def counter_states():
    return [GCounter(dict(enumerate(v))) for v in product(range(2), repeat=2)]


def pn_states():
    return [PNCounter(i, d) for i, d in product(counter_states(), repeat=2)]


def set_states():
    tags = [(0, 1), (1, 1)]
    return [ORSet({"x": adds}, removed)
            for adds, removed in product(subsets(tags), repeat=2)]


def register_states():
    return [LWWRegister()] + [
        LWWRegister(str(i), ((i, 0), i)) for i in range(3)
    ]


@pytest.mark.parametrize("states", [
    counter_states(), pn_states(), set_states(), register_states(),
], ids=["G", "PN", "OR-set", "LWW"])
def test_finite_join_laws(states):
    for a in states:
        assert a.merge(a).canonical() == a.canonical()
    for a, b in product(states, repeat=2):
        assert a.merge(b).canonical() == b.merge(a).canonical()
    for a, b, c in product(states, repeat=3):
        assert a.merge(b).merge(c).canonical() == a.merge(b.merge(c)).canonical()


def test_remove_before_add_and_concurrent_add():
    add = ORSet()
    delta_add = add.add("x", (0, 1))
    delta_remove = add.remove("x")
    concurrent = ORSet()
    delta_concurrent = concurrent.add("x", (1, 1))
    result = ORSet().merge(delta_remove).merge(delta_add).merge(delta_concurrent)
    assert result.value() == {"x"}
    assert result.canonical() == add.merge(concurrent).canonical()
