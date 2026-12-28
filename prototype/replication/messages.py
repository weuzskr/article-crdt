"""Messages de propagation transportés par le réseau simulé (spec article 2, 6.2).

La diffusion directe continue d'envoyer l'`Operation` nue ; les lots et
l'anti-entropie utilisent les enveloppes ci-dessous.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.operation import Operation

BATCH_HEADER_BYTES = 8      # en-tête d'un lot (compté une fois par message)


def vector_bytes(n_nodes: int) -> int:
    """Taille d'un vecteur de connaissance transporté : 8 octets par nœud."""
    return 8 * n_nodes


@dataclass(frozen=True)
class BatchMessage:
    ops: tuple[Operation, ...]


@dataclass(frozen=True)
class SyncRequest:
    vector: dict[int, int]
    session: int = 0


@dataclass(frozen=True)
class SyncResponse:
    vector: dict[int, int]
    ops: tuple[Operation, ...]
    session: int = 0


@dataclass(frozen=True)
class SyncPush:
    ops: tuple[Operation, ...]
