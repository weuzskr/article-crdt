"""Codage JSON explicite des opérations et des états utilisés par le banc."""
from __future__ import annotations

from conflict.strategies.crdt import GCounter, PNCounter, ORSet, LWWRegister
from core.clocks import VectorClock
from core.operation import Operation, OpKind


def encode(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, VectorClock):
        return ["vc", encode(value.entries())]
    if isinstance(value, GCounter):
        return ["g", encode(value.values)]
    if isinstance(value, PNCounter):
        return ["pn", encode(value.inc), encode(value.dec)]
    if isinstance(value, ORSet):
        return ["or", encode(value.tags), encode(value.tombstones)]
    if isinstance(value, LWWRegister):
        return ["lww", encode(value.val), encode(value.stamp)]
    if isinstance(value, dict):
        return ["dict", [[encode(k), encode(v)] for k, v in value.items()]]
    if isinstance(value, tuple):
        return ["tuple", [encode(v) for v in value]]
    if isinstance(value, (set, frozenset)):
        return ["set", [encode(v) for v in sorted(value, key=repr)]]
    if isinstance(value, list):
        return ["list", [encode(v) for v in value]]
    raise TypeError(f"Valeur non prise en charge : {type(value).__name__}")


def decode(value):
    if not isinstance(value, list):
        return value
    tag, *parts = value
    if tag == "vc":
        return VectorClock(decode(parts[0]))
    if tag == "g":
        return GCounter(decode(parts[0]))
    if tag == "pn":
        return PNCounter(decode(parts[0]), decode(parts[1]))
    if tag == "or":
        return ORSet(decode(parts[0]), decode(parts[1]))
    if tag == "lww":
        return LWWRegister(decode(parts[0]), decode(parts[1]))
    if tag == "dict":
        return {decode(k): decode(v) for k, v in parts[0]}
    if tag == "tuple":
        return tuple(decode(v) for v in parts[0])
    if tag == "set":
        return set(decode(v) for v in parts[0])
    if tag == "list":
        return [decode(v) for v in parts[0]]
    raise ValueError(f"Type JSON inconnu : {tag}")


def encode_operation(op: Operation) -> dict:
    return {"key": op.key, "kind": op.kind.value, "payload": encode(op.payload),
            "timestamp": list(op.timestamp), "vc": encode(op.vector_clock),
            "source": op.source_node, "id": list(op.op_id), "oracle": encode(op.oracle_vc)}


def decode_operation(data: dict) -> Operation:
    return Operation(data["key"], OpKind(data["kind"]), decode(data["payload"]),
                     tuple(data["timestamp"]), decode(data["vc"]), data["source"],
                     tuple(data["id"]), decode(data["oracle"]))
