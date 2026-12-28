"""Export des lignes `tabular` des tableaux de la section VII de main.tex.

Usage : python -m experiments.export_latex results/summary.csv [autre.csv ...] [--table res_loss]

Chaque tableau est précédé d'un commentaire `%` donnant l'en-tête de colonnes
attendu, car plusieurs colonnes diffèrent de la version provisoire de l'article.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

MODE_LABEL = {"lww": "LWW-pur", "vector": "VC-pur", "crdt": "CRDT-pur", "hybrid": "Hybride"}
MODE_ORDER = ["lww", "vector", "crdt", "hybrid"]
SIZES = [3, 8, 16, 32]


def fr(x, nd: int = 1) -> str:
    """Nombre au format français : virgule décimale « {,} », espace fine « \\, » pour les milliers."""
    if x is None or x == "":
        return "---"
    x = float(x)
    if nd == 0:
        return f"{int(round(x)):,}".replace(",", "\\,")
    ent, dec = f"{x:,.{nd}f}".split(".")
    return ent.replace(",", "\\,") + "{,}" + dec


def pm(row: dict, key: str, nd: int = 1) -> str:
    m, h = row.get(f"{key}_mean"), row.get(f"{key}_ci95")
    if m in (None, ""):
        return "---"
    return f"{fr(m, nd)} \\(\\pm\\) {fr(h, nd)}"


def _bold(mode: str, cells: list[str]) -> str:
    if mode == "hybrid":
        cells = [f"\\textbf{{{c}}}" for c in cells]
    return " & ".join(cells) + " \\\\\n\\hline\n"


def _rows(summary: list[dict], scenario: str, n_nodes: int = 3) -> dict[str, dict]:
    return {r["mode"]: r for r in summary if r["scenario"] == scenario and int(r["n_nodes"]) == n_nodes}


def _pct(part, total) -> str:
    return fr(100.0 * float(part) / float(total)) if float(total) else "---"


def load_summaries(paths: list[Path]) -> list[dict]:
    summary: list[dict] = []
    for path in paths:
        summary.extend(csv.DictReader(Path(path).open()))
    tags = {(r.get("code_version"), r.get("config")) for r in summary if r["scenario"] in ("reference", "scale")}
    if len({t[0] for t in tags}) > 1:
        print(f"% ATTENTION : résumés issus de versions de code différentes : {sorted({t[0] for t in tags})}", file=sys.stderr)
    return summary


def render(summary_csv: "Path | list[Path]") -> dict[str, str]:
    paths = summary_csv if isinstance(summary_csv, (list, tuple)) else [summary_csv]
    summary = load_summaries([Path(p) for p in paths])
    out: dict[str, str] = {}
    ref = _rows(summary, "reference")

    # tab:res_loss — comptabilité PAR ÉCRITURE (indépendante du nombre de nœuds).
    t = ("% Colonnes : Configuration & Écritures en conflit & Perdues (silencieuses) & Perdues (tolérées) "
         "& Fusionnées & Signalées & Inversions causales\n"
         "% Base : écritures en conflit (moyenne sur les répétitions) ; pourcentages relatifs à cette base.\n")
    for m in MODE_ORDER:
        r = ref.get(m)
        if not r:
            continue
        base = r["w_conflicted_mean"]
        t += _bold(m, [MODE_LABEL[m], f"{fr(base, 0)} ({_pct(base, r['w_total_mean'])}\\,\\% des écritures)",
                       f"{fr(r['w_lost_mean'], 0)} ({_pct(r['w_lost_mean'], base)}\\,\\%)",
                       f"{fr(r['w_tolerated_mean'], 0)} ({_pct(r['w_tolerated_mean'], base)}\\,\\%)",
                       fr(r["w_merged_mean"], 0), fr(r["w_signaled_mean"], 0), fr(r["w_inverted_mean"], 0)])
    out["res_loss"] = t

    # tab:strategy_mix — par ÉVÉNEMENT de résolution (une résolution par réplique réceptrice).
    h = ref.get("hybrid")
    t = "% Colonnes : Stratégie retenue & Résolutions & Part & Coût CPU médian\n% Base : événements de résolution sur toutes les répliques.\n"
    if h:
        for strat, label in (("business", "Règle métier"), ("crdt", "CRDT"), ("vector", "Horloges vectorielles"), ("lww", "LWW")):
            n = float(h[f"n_{strat}_mean"]); share = 100 * float(h[f"share_{strat}_mean"])
            cost_us = float(h[f"cpu_{strat}_ns_p50_mean"]) / 1000.0
            t += f"{label} & {fr(n, 0)} & {fr(share)}\\,\\% & {fr(cost_us)} \\(\\mu\\)s \\\\\n\\hline\n"
    out["strategy_mix"] = t

    # tab:res_perf — coûts CPU et occupation simulée (pas de latence réseau en simulation).
    t = ("% Colonnes : Configuration & Coût réception sans conflit p50 (µs) & Coût résolution p50 (µs, pooled) "
         "& Occupation simulée (\\%) & Convergence après la dernière écriture (ms)\n"
         "% Les latences p50/p95 en ms de l'article ne sont pas mesurables en simulation mono-processus.\n")
    for m in MODE_ORDER:
        r = ref.get(m)
        if not r:
            continue
        t += _bold(m, [MODE_LABEL[m], fr(float(r["cpu_apply_ns_p50_mean"]) / 1000.0, 2),
                       fr(float(r["cpu_resolution_ns_p50_mean"]) / 1000.0, 2),
                       fr(100 * float(r["busy_fraction_mean"]), 2), pm(r, "convergence_ms", 1)])
    out["res_perf"] = t

    # tab:res_scale — octets/op et occupation simulée selon N.
    t = ("% Colonnes : Configuration & Métadonnées (octets/op) N=3,8,16,32 & Occupation simulée (\\%) N=3,8,16,32\n"
         "% N=3 : volume complet (33 334 op/nœud) ; N=8,16,32 : 3 334 op/nœud (voir docs/plans, ruling Task 13).\n")
    for m in MODE_ORDER:
        cells = [MODE_LABEL[m]]
        present = False
        rows_n = {}
        for n in SIZES:
            rows_n[n] = _rows(summary, "reference", n).get(m) or _rows(summary, "scale", n).get(m)
            present |= rows_n[n] is not None
        for n in SIZES:
            r = rows_n[n]; cells.append(fr(r["metadata_bytes_per_msg_mean"], 0) if r else "---")
        for n in SIZES:
            r = rows_n[n]; cells.append(fr(100 * float(r["busy_fraction_mean"]), 1) if r else "---")
        if present:
            t += _bold(m, cells)
    out["res_scale"] = t

    # tab:res_business — S4.
    s4 = _rows(summary, "s4")
    comments = {"lww": "Arbitrage temporel, indépendant du statut du client",
                "vector": "Arbitrage causal, indépendant du statut du client",
                "crdt": "Aucun CRDT n'exprime la priorité « membre fidélité »",
                "hybrid": "Délégation à la règle métier enregistrée"}
    t = "% Colonnes : Configuration & Résolutions correctes & Commentaire\n"
    for m in MODE_ORDER:
        r = s4.get(m)
        if not r:
            continue
        v = r["semantic_correctness_mean"]
        cell = "Non applicable" if v in ("", None) else f"{fr(100 * float(v))}\\,\\%"
        t += _bold(m, [MODE_LABEL[m], cell, comments[m]])
    out["res_business"] = t

    # tab:res_partition — S5, comptabilité par écriture.
    s5 = _rows(summary, "s5", 5) or _rows(summary, "s5", 3)
    t = ("% Colonnes : Configuration & Temps de convergence après rétablissement (s) & Écritures perdues "
         "(silencieuses + tolérées) & État final\n"
         "% Convergence mesurée depuis la levée de la partition alors que la charge continue 3,3 s au-delà :\n"
         "% elle vaut « fin de charge + une livraison (≈ 12 ms) » pour toutes les configurations et ne\n"
         "% mesure pas la vitesse de réconciliation (voir docs/2026-10-18-resultats-campagne.md, S5).\n")
    for m in MODE_ORDER:
        r = s5.get(m)
        if not r:
            continue
        lost = float(r["w_lost_mean"]); tol = float(r["w_tolerated_mean"])
        lost_cell = fr(lost, 0) + (f" (+ {fr(tol, 0)} tolérées)" if tol else "")
        state = "Convergent" if r["converged_mean"] not in ("", None) and float(r["converged_mean"]) == 1.0 else "Non convergent"
        if m == "hybrid":
            state += f", {fr(r['w_signaled_mean'], 0)} écritures signalées"
        t += _bold(m, [MODE_LABEL[m], pm(r, "convergence_ms", 0).replace(" \\(\\pm\\)", " ms \\(\\pm\\)") + " ms",
                       lost_cell, state])
    out["res_partition"] = t
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("summary", nargs="+", help="un ou plusieurs summary.csv (fusionnés)")
    ap.add_argument("--table", default=None)
    args = ap.parse_args()
    tables = render([Path(p) for p in args.summary])
    for name, body in tables.items():
        if args.table and name != args.table:
            continue
        print(f"% ---- {name} ----")
        print(body)


if __name__ == "__main__":
    main()
