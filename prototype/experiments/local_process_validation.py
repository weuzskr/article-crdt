"""Validation locale de ReplicaNode entre processus, via files IPC.

Ce banc n'utilise pas le réseau physique ni un stockage persistant. Les temps
de livraison incluent la sérialisation et l'attente dans les files locales.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import queue
import random
import time
import traceback
from pathlib import Path
from statistics import median

from config import Mode, SimConfig
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.operation import OpKind
from core.replica_node import ReplicaNode
from simulation.events import EventQueue
from simulation.metrics import Metrics


def workload(node: int, seed: int, count: int) -> list[tuple]:
    rng = random.Random(seed * 1000 + node)
    ops = []
    for i in range(count):
        kind = i % 5
        if kind == 0:
            ops.append((OpKind.COUNTER_DELTA, "counter", rng.choice([-1, 1, 2])))
        elif kind == 1:
            ops.append((rng.choice([OpKind.SET_ADD, OpKind.SET_REMOVE]), "set", rng.randrange(5)))
        elif kind == 2:
            ops.append((OpKind.REGISTER, "text", f"{node}:{i}"))
        elif kind == 3:
            ops.append((OpKind.RESERVATION, "reservation",
                        {"client": f"{node}:{i}", "loyalty": rng.random() < 0.5, "booked_at": None}))
        else:
            ops.append((OpKind.REGISTER, "tolerant", f"{node}:{i}"))
    return ops


class LocalTransport:
    def __init__(self, source: int, inboxes: list, clock) -> None:
        self.source, self.inboxes, self.clock = source, inboxes, clock

    def broadcast(self, src: int, op) -> int:
        assert src == self.source
        sent_at = self.clock()
        for dst, inbox in enumerate(self.inboxes):
            if dst != src:
                inbox.put((sent_at, op))
        return len(self.inboxes) - 1


def worker(node_id, inboxes, ready, start, epoch, results, mode_name, seed, count, interval_ms):
    try:
        cfg = SimConfig(n_nodes=len(inboxes))
        mode = Mode(mode_name)
        metadata = MetadataManager({
            "counter": KeyMetadata(DataType.COUNTER),
            "set": KeyMetadata(DataType.SET),
            "reservation": KeyMetadata(DataType.RESERVATION, business_rule="loyalty_first"),
            "tolerant": KeyMetadata(DataType.OPAQUE, causality_required=False),
        }, default=KeyMetadata(DataType.OPAQUE))
        events, metrics = EventQueue(), Metrics()
        clock = time.perf_counter
        ready.put(node_id)
        if not start.wait(30):
            raise TimeoutError("Départ non reçu")
        base = epoch.value
        elapsed = lambda: (clock() - base) * 1000
        transport = LocalTransport(node_id, inboxes, clock)
        node = ReplicaNode(node_id, cfg, mode, metadata, events, transport, metrics,
                           sim_now=elapsed, drift_ms=0.0)
        ops = workload(node_id, seed, count)
        for i, (kind, key, value) in enumerate(ops):
            events.schedule(i * interval_ms,
                            lambda k=kind, t=key, v=value: node.submit(k, t, v))
        delays = []
        deadline = clock() + 30
        expected = count * (len(inboxes) - 1)
        while clock() < deadline:
            while True:
                try:
                    sent_at, op = inboxes[node_id].get_nowait()
                except queue.Empty:
                    break
                delays.append((clock() - sent_at) * 1000)
                events.now = elapsed()
                node.deliver(op)
            events.now = elapsed()
            while events._heap and events._heap[0][0] <= events.now:
                import heapq
                _, _, callback = heapq.heappop(events._heap)
                callback()
                events.now = elapsed()
            if metrics.writes == count and metrics.deliveries == expected and not events.pending():
                break
            time.sleep(0.0002)
        else:
            raise TimeoutError(f"Nœud {node_id}: {metrics.writes} écritures, {metrics.deliveries} livraisons")
        results.put({"node": node_id, "snapshot": node.snapshot(),
                     "counter": node.read("counter"), "deliveries": metrics.deliveries,
                     "duplicates": metrics.duplicates, "delays_ms": delays})
    except Exception:
        results.put({"node": node_id, "error": traceback.format_exc()})


def run(mode: Mode, seed: int, nodes: int, count: int, interval_ms: float) -> dict:
    ctx = mp.get_context("spawn")
    inboxes = [ctx.Queue() for _ in range(nodes)]
    ready, results = ctx.Queue(), ctx.Queue()
    start, epoch = ctx.Event(), ctx.Value("d", 0.0)
    workers = [ctx.Process(target=worker, args=(i, inboxes, ready, start, epoch, results,
                                                mode.value, seed, count, interval_ms))
               for i in range(nodes)]
    try:
        for process in workers:
            process.start()
        for _ in workers:
            ready.get(timeout=35)
        epoch.value = time.perf_counter()
        start.set()
        rows = [results.get(timeout=40) for _ in workers]
        for row in rows:
            if "error" in row:
                raise RuntimeError(row["error"])
        delays = sorted(d for row in rows for d in row["delays_ms"])
        snapshots = [row["snapshot"] for row in rows]
        expected_counter = sum(value for n in range(nodes)
                               for kind, _, value in workload(n, seed, count)
                               if kind is OpKind.COUNTER_DELTA)
        return {"mode": mode.value, "seed": seed, "nodes": nodes, "writes_per_node": count,
                "interval_ms": interval_ms, "converged": all(s == snapshots[0] for s in snapshots),
                "counter_expected": expected_counter,
                "counter_values": [r["counter"] for r in rows],
                "deliveries": sum(r["deliveries"] for r in rows),
                "duplicates": sum(r["duplicates"] for r in rows),
                "delivery_p50_ms": median(delays) if delays else None,
                "delivery_p95_ms": delays[round(0.95 * (len(delays) - 1))] if delays else None}
    finally:
        start.set()
        for process in workers:
            if process.pid is not None:
                process.join(timeout=2)
                if process.is_alive():
                    process.terminate()
                    process.join()
        for channel in [*inboxes, ready, results]:
            channel.close()
            channel.join_thread()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--nodes", type=int, default=3)
    parser.add_argument("--writes", type=int, default=60)
    parser.add_argument("--interval-ms", type=float, default=1.0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.nodes < 2 or args.reps < 1 or args.writes < 5 or args.interval_ms <= 0:
        parser.error("Paramètres de campagne invalides")
    rows = [run(mode, seed, args.nodes, args.writes, args.interval_ms)
            for mode in Mode for seed in range(args.reps)]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(rows, stream, indent=2)
    for row in rows:
        print(row["mode"], row["seed"], "converged=", row["converged"], flush=True)


if __name__ == "__main__":
    main()
