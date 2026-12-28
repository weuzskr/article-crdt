from pathlib import Path
from config import Mode
from experiments.run_experiments import run_matrix
from experiments.export_latex import render


def test_render_produces_four_rows_per_table(tmp_path: Path):
    run_matrix(["reference", "s4", "s5"], list(Mode), [3], reps=1, quick=True, out_dir=tmp_path)
    tables = render(tmp_path / "summary.csv")
    for name in ("res_loss", "strategy_mix", "res_perf", "res_business", "res_partition"):
        assert tables[name].count(r"\\") >= 4, name
    assert r"\textbf{Hybride}" in tables["res_loss"] and "{,}" in tables["res_perf"]


def test_render_merges_several_summaries(tmp_path: Path):
    a = run_matrix(["reference"], [Mode.LWW, Mode.HYBRID], [3], reps=1, quick=True, out_dir=tmp_path / "a")
    b = run_matrix(["scale"], [Mode.LWW, Mode.HYBRID], [8], reps=1, quick=True, out_dir=tmp_path / "b")
    tables = render([a, b])
    assert tables["res_scale"].count(r"\\") == 2
    assert "---" in tables["res_scale"]            # tailles 16 et 32 absentes
    assert tables["res_scale"].count("---") == 8   # 2 lignes x (2 tailles x 2 colonnes) ; 3 et 8 présentes
