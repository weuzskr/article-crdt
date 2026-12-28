"""Moteur de résolution hybride (algorithme 5) et configurations forcées.

Sélection (mode HYBRID) : règle métier -> CRDT -> causalité requise -> LWW.
La sélection ne dépend que des métadonnées répliquées de la clé (condition C1).
"""
from __future__ import annotations

import time
from typing import Callable

from config import Mode
from conflict.strategies import business
from conflict.strategies.lww import resolve_lww
from conflict.strategies.vector import resolve_vector
from core.clocks import VectorClock
from core.metadata import KeyMetadata, MetadataManager
from core.operation import Outcome, Resolution, Strategy
from core.storage import Version


class HybridResolver:
    def __init__(self, metadata: MetadataManager, mode: Mode) -> None:
        self.metadata = metadata
        self.mode = mode

    # ---- sélection ---------------------------------------------------------
    def strategy_for(self, key: str) -> Strategy:
        md = self.metadata.get(key)
        if self.mode is Mode.LWW:
            return Strategy.LWW
        if self.mode is Mode.VECTOR:
            return Strategy.VECTOR
        if self.mode is Mode.CRDT:
            return Strategy.CRDT if md.is_crdt else Strategy.LWW
        return self._select_hybrid(md)

    @staticmethod
    def _select_hybrid(md: KeyMetadata) -> Strategy:
        if md.business_rule is not None:
            return Strategy.BUSINESS
        if md.is_crdt:
            return Strategy.CRDT
        if md.causality_required:
            return Strategy.VECTOR
        return Strategy.LWW

    def selection_cost_ns(self, key: str) -> int:
        t0 = time.perf_counter_ns()
        self.strategy_for(key)
        return time.perf_counter_ns() - t0

    # ---- résolution --------------------------------------------------------
    def resolve(self, key: str, local: Version, incoming: Version) -> Resolution:
        md = self.metadata.get(key)
        strategy = self.strategy_for(key)
        t0 = time.perf_counter_ns()
        if strategy is Strategy.CRDT:
            merged = local.value.merge(incoming.value)
            newest = max((local, incoming), key=lambda version: (version.timestamp, version.op_id))
            winner = Version(merged, newest.timestamp, None, newest.op_id,
                             newest.source_node, _merged_oracle(local, incoming))
            cpu = time.perf_counter_ns() - t0
            return Resolution(winner, strategy, Outcome.MERGED, None, cpu)

        if strategy is Strategy.BUSINESS:
            rule = business.RULES[md.business_rule]
            win, lose = rule(local, incoming, {"key": key})
        elif strategy is Strategy.VECTOR:
            win, lose = resolve_vector(local, incoming)
        else:
            win, lose = resolve_lww(local, incoming)
        cpu = time.perf_counter_ns() - t0

        result = win  # le gagnant conserve sa propre horloge (arbitrage associatif)
        if self.mode is Mode.HYBRID:
            outcome = Outcome.TOLERATED_LOSS if md.loss_tolerant else Outcome.SIGNALED
        else:
            outcome = Outcome.SILENT_LOSS
        return Resolution(result, strategy, outcome, lose, cpu)


    def pair_fn(self, key: str) -> Callable[[Version, Version], tuple[Version, Version]]:
        """Fonction d'arbitrage binaire (gagnant, perdant) de la stratégie de la clé."""
        strategy = self.strategy_for(key)
        if strategy is Strategy.BUSINESS:
            rule = business.RULES[self.metadata.get(key).business_rule]
            return lambda a, b: rule(a, b, {"key": key})
        if strategy is Strategy.VECTOR:
            return resolve_vector
        if strategy is Strategy.LWW:
            return resolve_lww
        raise ValueError("Pas d'arbitrage binaire pour la stratégie CRDT")

    def arbitrate(self, key: str, candidates: list[Version]) -> Version:
        """Gagnant déterministe d'une antichaîne : pli de l'arbitrage binaire
        dans l'ordre des op_id (indépendant de l'ordre de réception si la
        fonction binaire est commutative et associative, condition C2)."""
        fn = self.pair_fn(key)
        ordered = sorted(candidates, key=lambda v: v.op_id)
        winner = ordered[0]
        for v in ordered[1:]:
            winner = fn(winner, v)[0]
        return winner


def _merged_oracle(a: Version, b: Version) -> VectorClock:
    vc = a.oracle_vc.copy()
    vc.merge(b.oracle_vc)
    return vc
