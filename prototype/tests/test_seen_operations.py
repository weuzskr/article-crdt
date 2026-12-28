import random

from core.seen_operations import SeenOperations


def test_seen_pages_match_set_with_sparse_repeated_and_reordered_ids():
    rng = random.Random(42)
    identifiers = [(node, seq) for node in (0, 1, 31)
                   for seq in (-1025, -1, 0, 1, 1023, 1024, 1025, 2**48)]
    identifiers.extend((rng.randrange(32), rng.randrange(2**18)) for _ in range(1000))
    stream = identifiers * 3
    rng.shuffle(stream)
    seen = SeenOperations()
    expected = set()
    for op_id in stream:
        assert seen.add_if_new(op_id) == (op_id not in expected)
        expected.add(op_id)
