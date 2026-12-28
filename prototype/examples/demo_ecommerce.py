"""Exemple de la section V : stock = 5, deux décréments concurrents depuis
deux nœuds. En LWW le stock final vaut 4 (une vente perdue) ; en hybride
le PN-Counter fusionne et le stock vaut 3.

Usage : python -m examples.demo_ecommerce
"""
from __future__ import annotations

from config import Mode, SimConfig
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.operation import OpKind
from simulation.cluster import Cluster


def run(mode: Mode) -> None:
    mm = MetadataManager({"stock:article42": KeyMetadata(DataType.COUNTER)}, default=KeyMetadata(DataType.OPAQUE))
    cl = Cluster(SimConfig(n_nodes=2, jitter_ms=0.0, clock_drift_ms=0.0), mode, mm, seed=1)
    cl.submit(0.0, 0, OpKind.COUNTER_DELTA, "stock:article42", 5)      # stock initial
    cl.submit(50.0, 0, OpKind.COUNTER_DELTA, "stock:article42", -1)    # vente sur N1
    cl.submit(50.0, 1, OpKind.COUNTER_DELTA, "stock:article42", -1)    # vente concurrente sur N2
    cl.run()
    m = cl.metrics
    print(f"[{mode.value:6s}] stock final : N1={cl.nodes[0].read('stock:article42')} "
          f"N2={cl.nodes[1].read('stock:article42')} | conflits={m.conflicts_true} "
          f"pertes={m.silent_loss} fusions={m.merged} convergé={cl.converged()}")


if __name__ == "__main__":
    for mode in (Mode.LWW, Mode.HYBRID):
        run(mode)
