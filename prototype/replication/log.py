"""Journal des opérations connues d'un nœud, classées par source (spec article 2, 6.5).

Invariant : ce qu'un nœud connaît d'une source est un préfixe de ses écritures.
`known[src]` est donc à la fois le plus grand numéro de séquence reçu et le
nombre d'opérations journalisées pour cette source.
"""
from __future__ import annotations

from core.operation import Operation


class OpLog:
    def __init__(self) -> None:
        self._ops: dict[int, list[Operation]] = {}
        self.known: dict[int, int] = {}

    def append(self, op: Operation) -> None:
        src, seq = op.op_id
        expected = self.known.get(src, 0) + 1
        assert src == op.source_node and seq == expected, (
            f"préfixe rompu : source {src}, séquence {seq} reçue, {expected} attendue")
        self._ops.setdefault(src, []).append(op)
        self.known[src] = seq

    def vector(self) -> dict[int, int]:
        return dict(self.known)

    def missing_for(self, vector: dict[int, int]) -> tuple[Operation, ...]:
        """Opérations que le détenteur de `vector` n'a pas, triées par (source, séquence)."""
        return tuple(op for src in sorted(self._ops) for op in self._ops[src][vector.get(src, 0):])
