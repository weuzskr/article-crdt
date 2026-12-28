"""Exact duplicate detection for replica operation identifiers."""
from __future__ import annotations


class SeenOperations:
    """Store sequence numbers as sparse 1,024-bit pages per origin."""

    def __init__(self) -> None:
        self._pages: dict[tuple[int, int], int] = {}

    def add_if_new(self, op_id: tuple[int, int]) -> bool:
        origin, sequence = op_id
        page, offset = divmod(sequence, 1024)
        key = (origin, page)
        bit = 1 << offset
        seen = self._pages.get(key, 0)
        if seen & bit:
            return False
        self._pages[key] = seen | bit
        return True
