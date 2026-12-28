"""Compare les rapports JSON des répliques d'une même expérience."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def compare(paths):
    rows = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    if not rows:
        raise ValueError("Aucun rapport")
    first = rows[0]
    peers = first["peers"].split(",")
    config = ("peers", "mode", "seed", "writes_per_node", "interval_ms")
    if any(any(row[k] != first[k] for k in config) for row in rows):
        raise ValueError("Les configurations des rapports diffèrent")
    if sorted(row["node_id"] for row in rows) != list(range(len(peers))):
        raise ValueError("Il faut exactement un rapport par nœud")
    complete = all(row["complete"] for row in rows)
    converged = all(row["snapshot"] == first["snapshot"] for row in rows)
    counter_ok = all(row["counter"] == row["counter_expected"] for row in rows)
    passed = complete and converged and (counter_ok or first["mode"] in ("lww", "vector"))
    return {"mode": first["mode"], "nodes": len(rows), "complete": complete,
            "converged": converged, "counter_preserved": counter_ok,
            "passed": passed}, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="+", type=Path)
    parser.add_argument("--csv", type=Path, help="Nouveau fichier CSV par nœud")
    args = parser.parse_args()
    try:
        summary, rows = compare(args.reports)
        if args.csv:
            fields = ["node_id", "mode", "seed", "writes_per_node", "interval_ms", "complete",
                      "local_writes", "received_unique", "expected_remote", "elapsed_ms",
                      "duplicates", "send_to_receive_wall_ms_p50", "send_to_receive_wall_ms_p95",
                      "counter", "counter_expected"]
            with args.csv.open("x", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(rows)
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f"Erreur : {exc}\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not summary["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
