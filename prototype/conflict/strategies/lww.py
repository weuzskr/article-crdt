"""Résolution Last Write Wins (algorithme 3) : ordre total (horodatage, nœud)."""
from __future__ import annotations

from core.storage import Version


def version_rank(v: Version) -> tuple[tuple[int, int], int, int]:
    # Horodatage le plus récent d'abord ; à égalité, le plus petit identifiant
    # de nœud l'emporte (même convention que la résolution vectorielle).
    return (v.timestamp, -v.source_node, v.op_id[1])


def resolve_lww(a: Version, b: Version) -> tuple[Version, Version]:
    """Retourne (gagnant, perdant). Départage déterministe par `source_node`."""
    return (a, b) if version_rank(a) > version_rank(b) else (b, a)
