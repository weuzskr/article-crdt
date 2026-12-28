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


def _row(stocks, expected=5, converged=True, mode="hybrid"):
    return {"mode": mode, "stocks": stocks, "expected": expected,
            "converged": converged, "conflicts": 0, "merged": 0}


def test_verdict_classes():
    from interface import DIVERGED, EXACT, GAP, verdict
    assert verdict(_row([5, 5, 5])) == (EXACT, "Stock exact")
    assert verdict(_row([15, 15, 15])) == (GAP, "Écart de +10")
    assert verdict(_row([5, 4, 5]))[0] == DIVERGED
    assert verdict(_row([5, 5, 5], converged=False))[0] == DIVERGED
    assert verdict(_row([None, None]))[0] == GAP


def test_headline_counts_exact_modes():
    from interface import EXACT, GAP, headline
    rows = [_row([15, 15], mode="lww"), _row([5, 5], mode="crdt"), _row([5, 5])]
    code, text = headline(rows)
    assert code == GAP and text.startswith("2 modes sur 3") and "CRDT, Hybride" in text
    assert headline([_row([5, 5])])[0] == EXACT
    assert headline([_row([9, 9], mode="lww")])[1].startswith("LWW : écart de +4")


def test_scenario_summary_matches_simulation():
    from interface import scenario_summary, stocks_text
    summary = scenario_summary(3, 5)
    assert summary == {"initial": 20, "sold": 15, "expected": 5}
    assert simulate(Mode.HYBRID, 3, 5, 42, False)["expected"] == summary["expected"]
    assert stocks_text([5, 5, 5]) == "5  5  5"
    assert stocks_text([5] * 8) == "5 sur les 8 nœuds"
