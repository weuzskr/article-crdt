"""Résolution par horloges vectorielles (algorithme 4) : dominance causale,
puis vecteur dominant (score = somme des composantes), puis identifiant de nœud."""
from __future__ import annotations

from core.storage import Version


def resolve_vector(a: Version, b: Version) -> tuple[Version, Version]:
    """Retourne (gagnant, perdant)."""
    if a.vector_clock is None or b.vector_clock is None:
        raise ValueError("Arbitrage vectoriel sans horloge vectorielle")
    # Strict dominance implies a greater sum for nonnegative vector clocks.
    ka = (a.vector_clock.score(), -a.source_node, a.op_id[1])
    kb = (b.vector_clock.score(), -b.source_node, b.op_id[1])
    return (a, b) if ka > kb else (b, a)
