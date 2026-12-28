"""Filet de reproductibilité : la diffusion directe redonne les chiffres de l'article 1.

Les valeurs attendues ont été figées avant l'ajout des protocoles de propagation.
Ce fichier ne doit plus être modifié.
"""
from config import Mode, SimConfig
from experiments.run_experiments import run_one
from experiments.scenarios import reference

KEYS = ("w_total", "w_conflicted", "w_lost", "w_incorporated", "w_inverted", "messages",
        "metadata_bytes", "conflicts_true", "converged", "convergence_ms", "last_state_change_ms")
REFERENCE_QUICK_LWW_EXPECTED = {
    "w_total": 4962, "w_conflicted": 1570, "w_lost": 971, "w_incorporated": 576,
    "w_inverted": 1038, "messages": 9924, "metadata_bytes": 178632, "conflicts_true": 2757,
    "converged": True, "convergence_ms": 11.99680698300358,
    "last_state_change_ms": 844.9968069830036,
}
REFERENCE_QUICK_HYBRID_EXPECTED = {
    "w_total": 4962, "w_conflicted": 1571, "w_lost": 0, "w_incorporated": 466,
    "w_inverted": 0, "messages": 9924, "metadata_bytes": 330436, "conflicts_true": 2759,
    "converged": True, "convergence_ms": 11.99680698300358,
    "last_state_change_ms": 844.9968069830036,
}


def test_direct_propagation_reproduces_article_1_lww():
    r = run_one(reference(3, quick=True), Mode.LWW, 0)
    assert {k: r[k] for k in KEYS} == REFERENCE_QUICK_LWW_EXPECTED


def test_direct_propagation_reproduces_article_1_hybrid():
    r = run_one(reference(3, quick=True), Mode.HYBRID, 0)
    assert {k: r[k] for k in KEYS} == REFERENCE_QUICK_HYBRID_EXPECTED


def test_default_config_is_direct():
    cfg = SimConfig()
    assert (cfg.propagation, cfg.propagation_period_ms, cfg.anti_entropy_fanout) == ("direct", 0.0, 1)
