"""Règles métiers : fonctions pures (a, b, ctx) -> (gagnant, perdant).

La responsabilité de la commutativité (condition C2) incombe à l'application ;
`check_commutativity` est le mode de test annoncé dans l'article.
"""
from __future__ import annotations

import random
from typing import Callable

from core.storage import Version

Rule = Callable[[Version, Version, dict], tuple[Version, Version]]


def loyalty_first(a: Version, b: Version, ctx: dict) -> tuple[Version, Version]:
    """Réservation : le membre fidélité l'emporte ; sinon le premier réservé ;
    sinon le nœud d'identifiant le plus petit."""
    ra, rb = a.value, b.value
    la, lb = bool(ra.get("loyalty")), bool(rb.get("loyalty"))
    if la != lb:
        return (a, b) if la else (b, a)
    ka = (ra.get("booked_at") or a.timestamp, a.source_node, a.op_id[1])
    kb = (rb.get("booked_at") or b.timestamp, b.source_node, b.op_id[1])
    return (a, b) if ka < kb else (b, a)


RULES: dict[str, Rule] = {"loyalty_first": loyalty_first}


def check_commutativity(rule: Rule, samples: list[Version], rng: random.Random, rounds: int = 100) -> list[str]:
    """Soumet la règle à des paires aléatoires dans les deux ordres ; retourne
    les violations (gagnant différent selon l'ordre des arguments)."""
    violations: list[str] = []
    if len(samples) < 2:
        return violations
    for _ in range(rounds):
        a, b = rng.sample(samples, 2)
        if rule(a, b, {})[0] is not rule(b, a, {})[0]:
            violations.append(f"non commutatif pour op_id {a.op_id} / {b.op_id}")
    return sorted(set(violations))
