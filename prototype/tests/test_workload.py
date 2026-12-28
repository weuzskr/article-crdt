import random
from collections import Counter
from config import SimConfig
from core.metadata import DataType
from simulation.workload import ZipfSampler, build_metadata, generate


def test_zipf_is_skewed_and_deterministic():
    za, zb = ZipfSampler(1000, 0.99, random.Random(1)), ZipfSampler(1000, 0.99, random.Random(1))
    a = [za.sample() for _ in range(5000)]
    b = [zb.sample() for _ in range(5000)]
    assert a == b and Counter(a)[0] > 0.05 * len(a)


def test_key_type_proportions():
    cfg = SimConfig(n_keys=10000)
    mm = build_metadata(cfg, random.Random(0))
    types = Counter(mm.get(f"k{i}").data_type for i in range(cfg.n_keys))
    assert types[DataType.COUNTER] == 1000 and types[DataType.SET] == 1000
    assert types[DataType.RESERVATION] == 1000 and types[DataType.OPAQUE] == 7000
    tolerant = sum(mm.get(f"k{i}").loss_tolerant for i in range(cfg.n_keys))
    assert tolerant == 1750


def test_generate_is_deterministic_and_balanced():
    cfg = SimConfig(n_keys=100, ops_per_node=200)
    mm = build_metadata(cfg, random.Random(0))
    ops1 = generate(cfg, mm, random.Random(5), n_nodes=3)
    ops2 = generate(cfg, mm, random.Random(5), n_nodes=3)
    assert ops1 == ops2 and len(ops1) == 600
    assert Counter(o.node for o in ops1) == {0: 200, 1: 200, 2: 200}
