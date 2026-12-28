"""Transport TCP JSON pour les essais sur un réseau local contrôlé."""
from __future__ import annotations

import json
import queue
import socket
import socketserver
import threading
import time

from network_lab.codec import encode_operation, decode_operation

MAX_FRAME = 1_048_576


class _Receiver(socketserver.StreamRequestHandler):
    def handle(self):
        while not self.server.stopping.is_set():
            line = self.rfile.readline(MAX_FRAME + 1)
            if not line:
                return
            if len(line) > MAX_FRAME or not line.endswith(b"\n"):
                return
            try:
                frame = json.loads(line)
                op = decode_operation(frame["operation"])
                self.server.incoming.put((frame["sent_ns"], op))
            except (ValueError, TypeError, KeyError, IndexError) as exc:
                self.server.errors.put(f"Message illisible : {exc}")
                return


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class TcpTransport:
    def __init__(self, node_id, peers, bind):
        self.node_id, self.peers = node_id, peers
        self.incoming = queue.Queue()
        self.errors = queue.Queue()
        self.stopping = threading.Event()
        self.server = _Server((bind, peers[node_id][1]), _Receiver)
        self.server.incoming = self.incoming
        self.server.errors = self.errors
        self.server.stopping = self.stopping
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self.outboxes = {}
        self.threads = []
        for peer, address in enumerate(peers):
            if peer != node_id:
                box = self.outboxes[peer] = queue.Queue()
                thread = threading.Thread(target=self._send, args=(address, box), daemon=True)
                thread.start()
                self.threads.append(thread)

    def broadcast(self, src, op):
        if src != self.node_id:
            raise ValueError("Source incorrecte")
        frame = json.dumps({"sent_ns": time.time_ns(), "operation": encode_operation(op)},
                           separators=(",", ":"), allow_nan=False).encode() + b"\n"
        if len(frame) > MAX_FRAME:
            raise ValueError("Message trop volumineux")
        for box in self.outboxes.values():
            box.put(frame)
        return len(self.outboxes)

    def _send(self, address, box):
        connection = None
        try:
            while not self.stopping.is_set():
                try:
                    frame = box.get(timeout=0.2)
                except queue.Empty:
                    continue
                while not self.stopping.is_set():
                    try:
                        if connection is None:
                            connection = socket.create_connection(address, timeout=2)
                        connection.sendall(frame)
                        box.task_done()
                        break
                    except OSError:
                        if connection is not None:
                            connection.close()
                            connection = None
                        self.stopping.wait(0.25)
        finally:
            if connection is not None:
                connection.close()

    def drained(self):
        return all(box.unfinished_tasks == 0 for box in self.outboxes.values())

    def close(self):
        self.stopping.set()
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join(timeout=2)
        for thread in self.threads:
            thread.join(timeout=3)
