import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from conflict.strategies.crdt import GCounter, PNCounter, ORSet, LWWRegister
from core.clocks import VectorClock
from network_lab.codec import encode, decode
from network_lab.compare import compare


@pytest.mark.parametrize("value", [
    VectorClock({0: 3, 2: 1}), GCounter({0: 2}),
    PNCounter(GCounter({0: 3}), GCounter({1: 1})),
    ORSet({"x": {(0, 1)}}, {(1, 2)}), LWWRegister("x", ((12, 0), 1)),
    {"a": (1, 2), "b": {3, 4}},
])
def test_json_codec_roundtrip(value):
    restored = decode(json.loads(json.dumps(encode(value))))
    assert restored == value


@pytest.mark.parametrize("mode", ["lww", "vector", "crdt", "hybrid"])
def test_tcp_replicas_on_loopback(tmp_path, mode):
    sockets = [socket.socket() for _ in range(2)]
    try:
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        peers = ",".join(f"127.0.0.1:{sock.getsockname()[1]}" for sock in sockets)
    finally:
        for sock in sockets:
            sock.close()
    root = Path(__file__).resolve().parents[1]
    paths = [tmp_path / f"node{i}.json" for i in range(2)]
    start = str(time.time() + 2)
    processes = []
    try:
        for i in range(2):
            processes.append(subprocess.Popen([
                sys.executable, "-m", "network_lab.run", "--node-id", str(i),
                "--peers", peers, "--mode", mode, "--writes", "15",
                "--interval-ms", "1", "--start-at", start, "--timeout", "15",
                "--out", str(paths[i]),
            ], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        for process in processes:
            out, err = process.communicate(timeout=25)
            assert process.returncode == 0, (out, err)
        summary, _ = compare(paths)
        assert summary["passed"], summary
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.wait()
