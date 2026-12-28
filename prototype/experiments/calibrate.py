"""Calibration des temps de service : mesure les coûts CPU médians sur la
charge de référence (mode rapide) et imprime un dict `DEFAULT_SERVICE_US`
à reporter dans `config.py`.

Usage : python -m experiments.calibrate
"""
from __future__ import annotations

from config import Mode
from experiments.run_experiments import run_one
from experiments.scenarios import reference


def main() -> None:
    hyb = run_one(reference(3, quick=True), Mode.HYBRID, rep=0)
    lww = run_one(reference(3, quick=True), Mode.LWW, rep=0)
    us = lambda ns: round(max(ns, 1.0) / 1000.0, 1)
    apply_ns = hyb["cpu_apply_ns_p50"]
    # Le service d'une résolution = réception (apply) + coût propre de la stratégie.
    service = {
        "local_write": us(hyb["cpu_local_write_ns_p50"]),
        "apply": us(apply_ns),
        "lww": us(apply_ns + lww["cpu_lww_ns_p50"]),
        "vector": us(apply_ns + hyb["cpu_vector_ns_p50"]),
        "crdt": us(apply_ns + hyb["cpu_crdt_ns_p50"]),
        "business": us(apply_ns + hyb["cpu_business_ns_p50"]),
    }
    print("# Coûts CPU médians mesurés (µs) — à coller dans config.DEFAULT_SERVICE_US")
    print("DEFAULT_SERVICE_US: dict[str, float] = {")
    for k, v in service.items():
        print(f'    "{k}": {v},')
    print("}")
    print(f"# coût médian de la sélection : {hyb['selection_ns_p50'] / 1000.0:.2f} µs")


if __name__ == "__main__":
    main()
