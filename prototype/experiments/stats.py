"""Statistiques descriptives : moyenne et demi-largeur d'IC à 95 % (Student)."""
from __future__ import annotations

from statistics import mean, stdev

# Quantiles t_{0.975, ddl} pour ddl = 1..9 ; 1,96 au-delà.
_T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262}


def mean_ci95(values: list[float]) -> tuple[float, float]:
    vals = [float(v) for v in values]
    if not vals:
        return (0.0, 0.0)
    m = mean(vals)
    n = len(vals)
    if n < 2:
        return (m, 0.0)
    t = _T975.get(n - 1, 1.96)
    return (m, t * stdev(vals) / n ** 0.5)
