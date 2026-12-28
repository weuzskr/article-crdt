"""Configuration globale du prototype (simulation mono-processus).

Toutes les valeurs par défaut proviennent de la spécification
`docs/specs/2026-10-16-prototype-simulation-design.md`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Mode(Enum):
    """Configuration de résolution : trois lignes de base et l'hybride."""

    LWW = "lww"
    VECTOR = "vector"
    CRDT = "crdt"
    HYBRID = "hybrid"


# Temps de service par type de traitement (microsecondes), calibrés le
# 2026-10-16 avec `python -m experiments.calibrate` (médianes CPU, Python 3.12).
# Pour une résolution, le service = coût de réception + coût de la stratégie.
DEFAULT_SERVICE_US: dict[str, float] = {
    "local_write": 24.7,   # écriture locale complète
    "apply": 15.1,         # réception sans conflit (détection + stockage)
    "lww": 15.9,           # réception + arbitrage LWW      (15,1 + 0,8)
    "vector": 17.9,        # réception + arbitrage vectoriel (15,1 + 2,8)
    "crdt": 24.1,          # réception + fusion CRDT         (15,1 + 9,0)
    "business": 17.0,      # réception + règle métier        (15,1 + 1,9)
}


@dataclass
class SimConfig:
    n_nodes: int = 3
    latency_ms: float = 10.0          # aller simple (RTT 20 ms)
    jitter_ms: float = 2.0
    clock_drift_ms: float = 50.0      # dérive max ± par nœud
    duplicate_rate: float = 0.0
    n_keys: int = 10000
    zipf_theta: float = 0.99
    frac_crdt: float = 0.20           # moitié compteurs, moitié ensembles
    frac_business: float = 0.10
    frac_loss_tolerant: float = 0.25  # fraction des clés opaques
    read_ratio: float = 0.5
    clients_per_node: int = 32
    ops_per_node: int = 33334
    inter_arrival_ms: float = 0.25   # 4 op/ms par nœud : 12 000 op/s à 3 nœuds, comme la plateforme de l'article
    propagation: str = "direct"       # protocole de diffusion ("direct" = article 1)
    propagation_period_ms: float = 0.0  # période des envois groupés et des rondes (0 = sans objet)
    anti_entropy_fanout: int = 1      # pairs contactés par nœud à chaque ronde d'anti-entropie
    service_us: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_SERVICE_US))
    seed: int = 42
