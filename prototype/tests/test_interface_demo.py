from config import Mode
from interface import simulate


def test_hybrid_demo_preserves_stock():
    for partition in (False, True):
        result = simulate(Mode.HYBRID, 3, 5, 42, partition)
        assert result["converged"]
        assert result["stocks"] == [result["expected"]] * 3


def test_demo_compares_all_modes():
    for mode in Mode:
        result = simulate(mode, 2, 2, 42, False)
        assert result["mode"] == mode.value
        assert result["converged"]
