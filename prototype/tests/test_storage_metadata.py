from core.metadata import DataType, KeyMetadata, MetadataManager
from core.storage import StorageEngine, Version
from core.clocks import VectorClock


def test_metadata_defaults_and_flags():
    mm = MetadataManager({"k1": KeyMetadata(DataType.COUNTER)}, default=KeyMetadata(DataType.OPAQUE))
    assert mm.get("k1").is_crdt and not mm.get("k1").loss_tolerant
    assert mm.get("absent").causality_required is True
    assert KeyMetadata(DataType.OPAQUE, causality_required=False).loss_tolerant


def _v(val, op_id):
    return Version(val, (0, 0), None, op_id, op_id[0], VectorClock())


def test_storage_siblings_and_snapshot_are_canonical():
    s1, s2 = StorageEngine(), StorageEngine()
    s1.put("k", _v("a", (1, 1))); s1.add_sibling("k", _v("b", (2, 1))); s1.add_sibling("k", _v("c", (3, 1)))
    s2.put("k", _v("a", (1, 1))); s2.add_sibling("k", _v("c", (3, 1))); s2.add_sibling("k", _v("b", (2, 1)))
    assert s1.snapshot() == s2.snapshot()
    s1.clear_siblings("k")
    assert s1.siblings("k") == [] and s1.snapshot() != s2.snapshot()
