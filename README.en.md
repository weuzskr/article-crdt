<p align="center">
  <img src="logo/ucad.jpeg" alt="Cheikh Anta Diop University of Dakar" height="110">
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="logo/edmi.jpeg" alt="Doctoral School of Mathematics and Computer Science (EDMI)" height="110">
</p>

<p align="center"><a href="README.md">Français</a> · <b>English</b></p>

# Multi-Master Replication Framework with a Hybrid Conflict Resolution Strategy

French version of the article by Ousmane Sankhare, together with the Python
prototype that produces the reported measurements. The article, the reports
and the graphical interface are written in French.

## Abstract

Multi-master replication keeps writes available on several replicas, at the
cost of conflicts when updates are concurrent. The article studies a mechanism
that chooses a resolution method according to the properties of the data and
the requirements of the application. It combines business rules, conflict-free
replicated data types (CRDT), causal information and timestamps. A prototype
evaluated by discrete-event simulation compares this mechanism with three
configurations that each rely on a single dominant strategy (LWW, vector
clocks, CRDT).

The conclusions apply to the simulated scenarios and depend on the rules
declared for the keys.

## Repository contents

| Path | Contents |
|---|---|
| `main.tex` | Source of the article |
| `Framework de réplication multi-maître avec stratégie hybride de résolution de conflits.pdf` | Compiled article |
| `logo/` | UCAD and EDMI logos |
| `arima/` | Same article in the ARIMA journal format (`article-arima.tex`, `article-arima.pdf`, journal class and logos) |
| `rapport_verification.md` | Scientific verification: consistency between the article and the code, campaigns, tests, limits of the guarantees, references consulted |
| `correction article.txt` | Decision and review received for the previous submission |
| `main_avant_revision.tex`, `main_avant_revision.pdf` | Longer version that predates the revision |
| `plan.tex`, `mail_encadreur.md` | Working documents |
| `prototype/` | Simulator, experiments, results and tests |
| `prototype.zip` | Archive of the `prototype/` folder, without virtual environment or caches |

## Compiling the article

    pdflatex main.tex
    pdflatex main.tex

The bibliography is included in `main.tex`. Two passes are enough to resolve
the cross-references. Compilation produces `main.pdf`, which the repository
ignores; the tracked PDF is a copy renamed with the title of the article.

## Prototype

The prototype uses only the Python standard library (3.10 or later). Only
`pytest` is needed to run the tests. Its structure is described in
`prototype/README.md`.

### Graphical interface

    cd prototype
    python interface.py

The window simulates concurrent sales of the same item on several nodes. It
compares the final stock of each replica with the expected stock, for one
resolution mode or for all four, with or without a network partition. It uses
Tkinter, which ships with Python on Windows.

![Interface window after simulating the four modes on three nodes](prototype/assets/capture-interface.png)

In this example, three nodes each sell five items from an initial stock
of 20. The CRDT and hybrid modes reach the expected stock of 5; the LWW and
vector clock modes show 15.

![Interface window with the partition enabled](prototype/assets/capture-interface-partition.png)

Here, eight nodes each sell twenty items from an initial stock of 165, with
the "Partition : isoler le nœud 0" box ticked (isolate node 0). The CRDT and
hybrid modes reach the expected stock of 5 on all eight nodes; the LWW and
vector clock modes show 145. Without the partition, the final stocks are the
same.

### Tests

    cd prototype
    python -m pytest -q

### Reproducing the campaigns of the article

From the `prototype` folder:

    python -m experiments.run_experiments --scenarios reference,s1,s2,s3,s4,s5 --sizes 3 --reps 5 --out results/verification_current
    python -m experiments.run_experiments --scenarios scale --sizes 8,16 --ops-per-node 3334 --reps 5 --out results/verification_scale_current

Each results folder contains one JSON file per run and a `summary.csv`
summary. The results used in the article are provided in
`prototype/results/verification_current` (120 runs on 3 nodes) and
`prototype/results/verification_scale_current` (40 runs on 8 and 16 nodes).

### Local multi-process validation

    python -m experiments.local_process_validation --reps 3 --nodes 3 --writes 60 --interval-ms 1 --out results/local_process_validation.json

This bench runs the prototype in three processes connected by local queues.
It does not test a physical network, persistence or failures.

## Scope and limits

- The tables of the article come from direct broadcast. The anti-entropy
  propagation mode present in the prototype was added afterwards and was not
  used to compute them.
- The convergence tests and the checks of the CRDT algebraic laws cover
  finite spaces. They are not a proof for every execution history.
- Convergence does not guarantee that business invariants are preserved.

Details are given in `rapport_verification.md`.
