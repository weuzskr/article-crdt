import json
from pathlib import Path
from config import Mode
from experiments.stats import mean_ci95
from experiments.scenarios import reference, s4_reservation, s5_partition
from experiments.run_experiments import run_one, run_matrix


def test_mean_ci95_student():
    m, h = mean_ci95([1.0, 2.0, 3.0, 4.0, 5.0])
    assert m == 3.0 and abs(h - 2.776 * (2.5 ** 0.5) / 5 ** 0.5) < 1e-3


def test_same_seed_gives_identical_simulation_metrics():
    sc = reference(3, quick=True)
    a, b = run_one(sc, Mode.HYBRID, rep=0), run_one(sc, Mode.HYBRID, rep=0)
    skip = {"wall_s", "runner_throughput_ops_s"} | {k for k in a if k.endswith("_ns_p50") or k.endswith("_ns_p95")}
    assert {k: v for k, v in a.items() if k not in skip} == {k: v for k, v in b.items() if k not in skip}


def test_s4_hybrid_is_fully_correct_and_lww_is_not():
    sc = s4_reservation(quick=True)
    assert run_one(sc, Mode.HYBRID, 0)["semantic_correctness"] == 1.0
    assert run_one(sc, Mode.CRDT, 0)["semantic_correctness"] is None
    assert run_one(sc, Mode.LWW, 0)["semantic_correctness"] < 0.9


def test_run_matrix_writes_summary(tmp_path: Path):
    out = run_matrix(["s1"], [Mode.LWW, Mode.HYBRID], [3], reps=2, quick=True, out_dir=tmp_path)
    rows = (tmp_path / "summary.csv").read_text().splitlines()
    assert len(rows) == 3 and "silent_loss_mean" in rows[0]
    assert len(list(tmp_path.glob("*.json"))) == 4


def test_s5_partition_holds_messages_and_measures_reconciliation():
    r = run_one(s5_partition(quick=True), Mode.HYBRID, 0)
    assert r["messages_held"] > 0 and r["convergence_ms"] > 0 and r["converged"]


def test_results_carry_provenance():
    r = run_one(reference(3, quick=True), Mode.LWW, 0)
    assert r["config"]["inter_arrival_ms"] == 0.25 and "service_us" in r["config"]
    assert isinstance(r["code_version"], str) and r["code_version"]


def test_s5_full_volume_partition_fits_inside_the_load():
    sc = s5_partition(quick=False)
    groups, start, end = sc.partition
    assert start < end <= sc.cfg.ops_per_node * sc.cfg.inter_arrival_ms
    assert end - start >= 20_000.0            # au moins 20 s de partition


def test_run_matrix_merges_runs_already_present_in_out_dir(tmp_path: Path):
    run_matrix(["s1"], [Mode.LWW], [3], reps=1, quick=True, out_dir=tmp_path)
    run_matrix(["s4"], [Mode.HYBRID], [3], reps=1, quick=True, out_dir=tmp_path)
    rows = (tmp_path / "summary.csv").read_text().splitlines()
    assert len(rows) == 3                     # en-tête + s1/lww + s4/hybrid
