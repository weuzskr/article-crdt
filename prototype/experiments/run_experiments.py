"""Lanceur d'expériences : matrice scénarios × configurations × tailles × répétitions.

Usage :
    python -m experiments.run_experiments [--quick] [--scenarios reference,s1,...]
        [--sizes 3,8,16,32] [--reps 5] [--out results] [--ops-per-node N]
"""
from __future__ import annotations

import argparse
import csv
import dataclasses
import json
import random
import subprocess
import time
from pathlib import Path

from config import Mode
from experiments.scenarios import SCENARIOS, Scenario, semantic_correctness
from experiments.stats import mean_ci95
from simulation.cluster import Cluster
from simulation.workload import apply

MODE_ORDER = [Mode.LWW, Mode.VECTOR, Mode.CRDT, Mode.HYBRID]
# Colonnes non déterministes (temps CPU), placées en fin de ligne.
CPU_SUFFIXES = ("_ns_p50", "_ns_p95")
CPU_KEYS = ("wall_s", "runner_throughput_ops_s")


def code_version() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                             cwd=Path(__file__).resolve().parent.parent, timeout=5)
        v = out.stdout.strip()
        if v:
            dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], capture_output=True,
                                   text=True, cwd=Path(__file__).resolve().parent.parent, timeout=5).stdout.strip()
            return v + ("-dirty" if dirty else "")
    except Exception:  # pragma: no cover - git absent
        pass
    return "unknown"


def run_one(scenario: Scenario, mode: Mode, rep: int) -> dict:
    cfg = scenario.cfg
    seed = cfg.seed + rep
    metadata = scenario.build_metadata(cfg, random.Random(seed))
    ops = scenario.build_ops(cfg, metadata, random.Random(seed + 1000), scenario.n_nodes)
    cluster = Cluster(cfg, mode, metadata, seed)
    if scenario.partition is not None:
        groups, start, end = scenario.partition
        cluster.partition(groups, start, end)
    apply(cluster, ops)
    n_ops = len(ops)
    del ops
    t0 = time.perf_counter()
    cluster.run()
    wall = time.perf_counter() - t0

    since = scenario.partition[2] if scenario.convergence_since == "partition_end" else cluster.metrics.last_write_ms
    summary = cluster.metrics.summary()
    cpu_part = {k: summary.pop(k) for k in list(summary) if k.endswith(CPU_SUFFIXES)}
    result = {
        "scenario": scenario.name, "mode": mode.value, "n_nodes": scenario.n_nodes,
        "rep": rep, "seed": seed, "n_ops": n_ops,
        "code_version": code_version(),
        "config": dataclasses.asdict(cfg),
        "converged": cluster.converged(),
        "convergence_ms": cluster.convergence_ms(since),
        "makespan_ms": cluster.makespan_ms,
        "messages_held": cluster.network.messages_held,
        "busy_fraction": cluster.busy_fraction,
        "sim_throughput_ops_s": (cluster.metrics.writes / (cluster.makespan_ms / 1000.0)) if cluster.makespan_ms else 0.0,
        "semantic_correctness": semantic_correctness(cluster, scenario),
        **cluster.per_write_metrics(),
        **summary,
        **cpu_part,
        "wall_s": wall,
        "runner_throughput_ops_s": (cluster.metrics.client_ops + cluster.metrics.deliveries) / wall if wall else 0.0,
    }
    return result


def _numeric_keys(rows: list[dict]) -> list[str]:
    keys: list[str] = []
    for k in rows[0]:
        if k in ("scenario", "mode", "n_nodes", "rep", "seed", "code_version", "config"):
            continue
        if all(isinstance(r.get(k), (int, float, bool)) or r.get(k) is None for r in rows):
            keys.append(k)
    return keys


def _config_tag(cfg: dict) -> str:
    keep = ("latency_ms", "jitter_ms", "clock_drift_ms", "n_keys", "zipf_theta", "frac_crdt", "frac_business",
            "frac_loss_tolerant", "read_ratio", "ops_per_node", "inter_arrival_ms")
    return ";".join(f"{k}={cfg[k]}" for k in keep)


def _aggregate(rows: list[dict]) -> dict:
    out = {"scenario": rows[0]["scenario"], "mode": rows[0]["mode"], "n_nodes": rows[0]["n_nodes"], "reps": len(rows),
           "code_version": rows[0]["code_version"], "config": _config_tag(rows[0]["config"])}
    for k in _numeric_keys(rows):
        vals = [r[k] for r in rows if r[k] is not None]
        if not vals:
            out[f"{k}_mean"], out[f"{k}_ci95"] = "", ""
            continue
        m, h = mean_ci95([float(v) for v in vals])
        out[f"{k}_mean"], out[f"{k}_ci95"] = m, h
    return out


def run_matrix(names: list[str], modes: list[Mode], sizes: list[int], reps: int, quick: bool,
               out_dir: Path, ops_per_node: int | None = None, verbose: bool = False) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    groups: dict[tuple, list[dict]] = {}
    for name in names:
        factory = SCENARIOS[name]
        for n in (sizes if name in ("reference", "scale") else [3]):
            for mode in modes:
                for rep in range(reps):
                    scenario = factory(quick, n)
                    if ops_per_node is not None:
                        scenario.cfg.ops_per_node = ops_per_node
                    res = run_one(scenario, mode, rep)
                    path = out_dir / f"{scenario.name}_{mode.value}_{scenario.n_nodes}_{rep}.json"
                    path.write_text(json.dumps(res, indent=1, default=str))
                    groups.setdefault((scenario.name, mode.value, scenario.n_nodes), []).append(res)
                    if verbose:
                        print(f"{scenario.name:9s} {mode.value:7s} N={scenario.n_nodes:2d} rep={rep} "
                              f"écritures={res['w_total']} en conflit={res['w_conflicted']} "
                              f"perdues={res['w_lost']} tolérées={res['w_tolerated']} "
                              f"converge={res['converged']} {res['wall_s']:.1f}s", flush=True)
                # Résumé reconstruit depuis TOUS les JSON du dossier après chaque exécution :
                # utilisable si la campagne est interrompue, et cumulatif entre invocations.
                rebuild_summary(out_dir)
    return out_dir / "summary.csv"


def rebuild_summary(out_dir: Path) -> Path:
    groups: dict[tuple, list[dict]] = {}
    for path in sorted(Path(out_dir).glob("*.json")):
        res = json.loads(path.read_text())
        groups.setdefault((res["scenario"], res["mode"], res["n_nodes"]), []).append(res)
    rows = [_aggregate(g) for g in groups.values()]
    summary = Path(out_dir) / "summary.csv"
    if rows:
        _write_summary(summary, rows)
    return summary


def _write_summary(path: Path, rows: list[dict]) -> None:
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--scenarios", default="reference,s1,s2,s3,s4,s5")
    ap.add_argument("--sizes", default="3,8,16,32")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--modes", default="lww,vector,crdt,hybrid")
    ap.add_argument("--out", default="results")
    ap.add_argument("--ops-per-node", type=int, default=None)
    ap.add_argument("--rebuild-summary", action="store_true", help="reconstruit summary.csv depuis les JSON de --out, sans rien exécuter")
    args = ap.parse_args()
    if args.rebuild_summary:
        print(f"Résumé reconstruit : {rebuild_summary(Path(args.out))}")
        return
    if args.quick and args.reps == 5:
        args.reps = 1
    names = [s.strip() for s in args.scenarios.split(",") if s.strip()]
    sizes = [int(x) for x in args.sizes.split(",")]
    modes = [Mode(m.strip()) for m in args.modes.split(",")]
    path = run_matrix(names, modes, sizes, args.reps, args.quick, Path(args.out), args.ops_per_node, verbose=True)
    print(f"Résumé écrit dans {path}")


if __name__ == "__main__":
    main()
