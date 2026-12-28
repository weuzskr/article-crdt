from config import Mode
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.storage import Version
from core.clocks import VectorClock, Ordering
from core.operation import Strategy, Outcome
from conflict.resolver import HybridResolver
from conflict.strategies.crdt import PNCounter

MM = MetadataManager({
    "cnt": KeyMetadata(DataType.COUNTER),
    "res": KeyMetadata(DataType.RESERVATION, business_rule="loyalty_first"),
    "tol": KeyMetadata(DataType.OPAQUE, causality_required=False),
}, default=KeyMetadata(DataType.OPAQUE))


def _vc(i): v = VectorClock(); v.increment(i); return v
def _v(val, ts, node): return Version(val, ts, _vc(node), (node, 1), node, _vc(node))


def test_strategy_selection_follows_decision_tree():
    r = HybridResolver(MM, Mode.HYBRID)
    assert [r.strategy_for(k) for k in ("res", "cnt", "opaque", "tol")] == \
           [Strategy.BUSINESS, Strategy.CRDT, Strategy.VECTOR, Strategy.LWW]
    assert HybridResolver(MM, Mode.LWW).strategy_for("cnt") == Strategy.LWW
    assert HybridResolver(MM, Mode.CRDT).strategy_for("opaque") == Strategy.LWW
    assert HybridResolver(MM, Mode.CRDT).strategy_for("cnt") == Strategy.CRDT


def test_outcomes_by_mode():
    a, b = _v("a", (10, 0), 1), _v("b", (20, 0), 2)
    b.vector_clock.increment(2)   # score 2 > 1 : b domine par vecteur dominant
    hyb = HybridResolver(MM, Mode.HYBRID).resolve("opaque", a, b)
    assert hyb.outcome == Outcome.SIGNALED and hyb.discarded is a
    assert hyb.version is b and hyb.version.vector_clock == b.vector_clock
    assert HybridResolver(MM, Mode.HYBRID).resolve("tol", a, b).outcome == Outcome.TOLERATED_LOSS
    assert HybridResolver(MM, Mode.LWW).resolve("opaque", a, b).outcome == Outcome.SILENT_LOSS
    c = HybridResolver(MM, Mode.HYBRID).resolve("cnt", _v(PNCounter().increment(1, 2), (1, 0), 1), _v(PNCounter().increment(2, 3), (2, 0), 2))
    assert c.outcome == Outcome.MERGED and c.version.value.value() == 5 and c.cpu_ns > 0
