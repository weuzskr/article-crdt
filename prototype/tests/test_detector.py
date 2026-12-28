from conflict.detector import ConflictDetector, DetectionMode, Decision
from core.clocks import VectorClock
from core.storage import Version
from core.operation import Operation, OpKind


def _vc(*incs):
    v = VectorClock(); [v.increment(i) for i in incs]; return v


def _op(ts, node, vc):
    return Operation("k", OpKind.REGISTER, 1, ts, vc, node, (node, 1), vc.copy())


def test_vector_mode_follows_algorithm_1():
    d = ConflictDetector(DetectionMode.VECTOR)
    local = Version(0, (0, 0), _vc(1), (1, 1), 1, _vc(1))
    assert d.detect(None, _op((5, 0), 2, _vc(2))) == Decision.APPLY
    assert d.detect(local, _op((5, 0), 1, _vc(1, 1))) == Decision.APPLY
    assert d.detect(local, _op((5, 0), 1, _vc(1))) == Decision.STALE
    assert d.detect(local, _op((5, 0), 2, _vc(2))) == Decision.CONFLICT


def test_timestamp_mode_never_reports_conflict():
    d = ConflictDetector(DetectionMode.TIMESTAMP)
    local = Version(0, (10, 0), None, (1, 1), 1, _vc(1))
    assert d.detect(local, _op((9, 0), 2, _vc(2))) == Decision.STALE
    assert d.detect(local, _op((11, 0), 2, _vc(2))) == Decision.APPLY


def test_timestamp_tie_is_broken_by_smaller_node_like_resolve_lww():
    d = ConflictDetector(DetectionMode.TIMESTAMP)
    local_n2 = Version(0, (5, 0), None, (2, 1), 2, _vc(2))
    local_n1 = Version(0, (5, 0), None, (1, 1), 1, _vc(1))
    assert d.detect(local_n2, _op((5, 0), 1, _vc(1))) == Decision.APPLY   # nœud 1 < 2 : l'entrante gagne
    assert d.detect(local_n1, _op((5, 0), 2, _vc(2))) == Decision.STALE   # nœud 2 > 1 : la locale gagne
