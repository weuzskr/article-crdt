"""Exécute une réplique du banc réseau. Voir README.md pour les commandes."""
from __future__ import annotations

import argparse
import heapq
import json
import random
import statistics
import time
from pathlib import Path

from config import Mode, SimConfig
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.operation import OpKind
from core.replica_node import ReplicaNode
from network_lab.transport import TcpTransport
from simulation.events import EventQueue
from simulation.metrics import Metrics


def workload(node: int, seed: int, count: int):
    rng = random.Random(seed * 1000 + node)
    ops = []
    for i in range(count):
        match i % 5:
            case 0:
                ops.append((OpKind.COUNTER_DELTA, "counter", rng.choice([-1, 1, 2])))
            case 1:
                ops.append((rng.choice([OpKind.SET_ADD, OpKind.SET_REMOVE]), "set", rng.randrange(5)))
            case 2:
                ops.append((OpKind.REGISTER, "text", f"{node}:{i}"))
            case 3:
                ops.append((OpKind.RESERVATION, "reservation",
                            {"client": f"{node}:{i}", "loyalty": rng.random() < 0.5,
                             "booked_at": None}))
            case 4:
                ops.append((OpKind.REGISTER, "tolerant", f"{node}:{i}"))
    return ops


def parse_peers(value):
    peers = []
    for item in value.split(","):
        host, sep, port = item.strip().rpartition(":")
        if not sep or not host or not port.isdigit() or not 1 <= int(port) <= 65535:
            raise ValueError("Format attendu : hôte:port,hôte:port")
        peers.append((host, int(port)))
    if len(peers) < 2 or len(set(peers)) != len(peers):
        raise ValueError("Au moins deux adresses distinctes sont nécessaires")
    return peers


def run(args, peers):
    n = len(peers)
    mode = Mode(args.mode)
    metadata = MetadataManager({
        "counter": KeyMetadata(DataType.COUNTER),
        "set": KeyMetadata(DataType.SET),
        "reservation": KeyMetadata(DataType.RESERVATION, business_rule="loyalty_first"),
        "tolerant": KeyMetadata(DataType.OPAQUE, causality_required=False),
    }, default=KeyMetadata(DataType.OPAQUE))
    events, metrics = EventQueue(), Metrics()
    transport = TcpTransport(args.node_id, peers, args.bind)
    try:
        while time.time() < args.start_at:
            time.sleep(min(0.1, max(0, args.start_at - time.time())))
        start = time.perf_counter()
        elapsed = lambda: (time.perf_counter() - start) * 1000
        node = ReplicaNode(args.node_id, SimConfig(n_nodes=n), mode, metadata,
                           events, transport, metrics, sim_now=lambda: time.time() * 1000,
                           drift_ms=0.0)
        for i, (kind, key, payload) in enumerate(workload(args.node_id, args.seed, args.writes)):
            events.schedule(i * args.interval_ms,
                            lambda k=kind, t=key, v=payload: node.submit(k, t, v))
        received, delays = set(), []
        target = (n - 1) * args.writes
        deadline = time.perf_counter() + args.timeout
        while time.perf_counter() < deadline:
            if not transport.errors.empty():
                raise RuntimeError(transport.errors.get())
            while not transport.incoming.empty():
                sent_ns, op = transport.incoming.get_nowait()
                if (op.source_node not in range(n) or op.source_node == args.node_id
                        or op.op_id[0] != op.source_node or not 1 <= op.op_id[1] <= args.writes):
                    raise ValueError("Identifiant d'opération inattendu")
                if op.op_id not in received:
                    received.add(op.op_id)
                    delays.append((time.time_ns() - sent_ns) / 1_000_000)
                events.now = elapsed()
                node.deliver(op)
            events.now = elapsed()
            while events._heap and events._heap[0][0] <= events.now:
                _, _, callback = heapq.heappop(events._heap)
                callback()
                events.now = elapsed()
            if (metrics.writes == args.writes and len(received) == target
                    and not events.pending() and transport.drained()):
                break
            time.sleep(0.0005)
        complete = (metrics.writes == args.writes and len(received) == target
                    and not events.pending() and transport.drained())
        sorted_delays = sorted(delays)
        expected = sum(v for i in range(n) for kind, _, v in workload(i, args.seed, args.writes)
                       if kind is OpKind.COUNTER_DELTA)
        return {
            "node_id": args.node_id, "peers": args.peers, "mode": args.mode,
            "seed": args.seed, "writes_per_node": args.writes, "interval_ms": args.interval_ms,
            "complete": complete, "local_writes": metrics.writes,
            "received_unique": len(received), "expected_remote": target,
            "elapsed_ms": elapsed(), "duplicates": metrics.duplicates,
            "send_to_receive_wall_ms_p50": statistics.median(delays) if delays else None,
            "send_to_receive_wall_ms_p95": sorted_delays[round(.95 * (len(delays)-1))] if delays else None,
            "counter": node.read("counter"), "counter_expected": expected,
            "snapshot": node.snapshot(),
        }
    finally:
        transport.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node-id", type=int, required=True)
    parser.add_argument("--peers", required=True, help="Adresses ordonnées des répliques")
    parser.add_argument("--bind", default="127.0.0.1", help="Adresse locale d'écoute")
    parser.add_argument("--mode", choices=[m.value for m in Mode], default="hybrid")
    parser.add_argument("--writes", type=int, default=60)
    parser.add_argument("--interval-ms", type=float, default=2.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--start-at", type=float, default=0, help="Instant Unix commun, en secondes")
    parser.add_argument("--timeout", type=float, default=60, help="Durée maximale après départ, en secondes")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        peers = parse_peers(args.peers)
        if not 0 <= args.node_id < len(peers) or args.writes < 1 or args.interval_ms <= 0 or args.timeout <= 0:
            raise ValueError("Paramètres invalides")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as stream:
            result = run(args, peers)
            json.dump(result, stream, ensure_ascii=False, indent=2)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f"Erreur : {exc}\n")
    print(f"Nœud {args.node_id} : complet={result['complete']} ; résultat : {args.out}")
    if not result["complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
