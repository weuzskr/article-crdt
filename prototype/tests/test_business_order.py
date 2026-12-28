"""L'ordre de priorité de la règle de fidélité est stable sur les versions."""
from itertools import product

from conflict.strategies.business import loyalty_first
from core.clocks import VectorClock
from core.storage import Version


def test_loyalty_rule_matches_total_priority_on_finite_sample():
    versions = []
    for i, (loyalty, booked) in enumerate(product((False, True), (None, (8, 0), (12, 0)))):
        versions.append(Version(
            {"loyalty": loyalty, "booked_at": booked}, (10, 0), None,
            (i % 2, i // 2 + 1), i % 2, VectorClock()))

    def priority(v):
        return (-int(v.value["loyalty"]), v.value["booked_at"] or v.timestamp,
                v.source_node, v.op_id[1])

    def winner(a, b):
        return loyalty_first(a, b, {})[0]

    for a, b in product(versions, repeat=2):
        assert winner(a, b) is min((a, b), key=priority)
        assert winner(a, b) is winner(b, a)
    for a, b, c in product(versions, repeat=3):
        assert winner(winner(a, b), c) is winner(a, winner(b, c))
