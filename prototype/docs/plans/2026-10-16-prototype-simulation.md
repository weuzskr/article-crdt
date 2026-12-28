# Plan d'implémentation : prototype de réplication multi-maître hybride (simulation)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un prototype Python du framework de l'article, en simulation à événements discrets mono-processus, qui produit de vraies mesures pour les tableaux de la section VII de `main.tex`.

**Architecture:** Des composants purs (horloges, CRDT, stratégies, détecteur, résolveur) testés unitairement ; un simulateur (file d'événements, réseau simulé avec latence/gigue/partition, nœuds modélisés en serveurs FIFO) qui les orchestre ; une couche expériences (charge Zipf, scénarios S1 à S5, balayage N, CSV, export LaTeX). Quatre configurations partagent le même code : `lww`, `vector`, `crdt`, `hybrid`.

**Tech Stack:** Python 3.12, bibliothèque standard uniquement ; `pytest` (dans `.venv`, créé avec `uv`). Interpréteur : `/home/magatte/ousmane/Article_CRDT/prototype/.venv/bin/python`.

**Spec:** `docs/specs/2026-10-16-prototype-simulation-design.md`

## Global Constraints

- Racine du projet : `/home/magatte/ousmane/Article_CRDT/prototype/`. Toutes les commandes se lancent depuis cette racine.
- Python 3.10+, aucune dépendance hors bibliothèque standard dans le code produit ; `pytest` seulement pour les tests.
- Déterminisme : tout aléa passe par un `random.Random(seed)` explicite ; jamais `random` global, jamais `time.time()` dans la logique simulée. Le temps CPU (`time.perf_counter_ns`) ne sert qu'à la mesure et n'influence jamais la simulation.
- Métadonnées par clé immuables pendant une exécution (condition C1).
- Valeurs par défaut de la spec : latence aller simple 10 ms (RTT 20 ms), gigue 2 ms, dérive d'horloge ±50 ms, Zipf θ = 0,99, 10 000 clés, 20 % CRDT (moitié compteurs, moitié ensembles), 10 % règle métier, 70 % opaques dont 25 % tolérantes à la perte, 50 % lectures, 32 clients par nœud, 100 000 opérations totales à N = 3 (charge par nœud constante), 5 répétitions avec graine `base_seed + rep`.
- Encodage des octets de métadonnées commun à toutes les configurations (Task 9).
- Lancer les tests : `.venv/bin/python -m pytest -q`.
- Commits : le dossier `prototype/` devient un dépôt git à la Task 1 (`git init`), un commit par tâche.

## Review Focus

Entrées ou conditions que la spec implique sans les tester explicitement ; chaque ligne reçoit son test dans la tâche indiquée.

1. **Livraison dupliquée d'une même opération** (réseau simulé avec `duplicate_rate > 0`) : l'état final doit être identique à une livraison unique, pour les quatre configurations. Test dans Task 9.
2. **Opération reçue dont la clé n'a jamais été écrite localement** : appliquée directement, aucun conflit compté, aucun sibling. Test dans Task 8.
3. **Suppression OR-Set concurrente à un ajout du même élément** : l'élément reste présent (sémantique add-wins), et la suppression d'un élément absent est un no-op. Test dans Task 3.
4. **Égalité parfaite d'horodatage HLC entre deux nœuds** : LWW et règle métier départagent par `source_node`, sans dépendre de l'ordre d'arrivée. Test dans Task 4.
5. **Partition pendant laquelle un nœud reçoit des écritures locales pour une clé qu'il n'a pas encore vue** : au rétablissement, les messages retenus sont livrés et toutes les répliques convergent. Test dans Task 9.

---

### Task 1 : Squelette, configuration et horloges

**Files:**
- Create: `config.py`, `core/__init__.py`, `core/clocks.py`, `conflict/__init__.py`, `conflict/strategies/__init__.py`, `replication/__init__.py`, `simulation/__init__.py`, `experiments/__init__.py`, `tests/__init__.py`, `pytest.ini`, `README.md`
- Test: `tests/test_clocks.py`

**Interfaces:**
- Produces: `config.Mode` (Enum : `LWW`, `VECTOR`, `CRDT`, `HYBRID`) ; `config.SimConfig` (dataclass, champs : `n_nodes:int=3`, `latency_ms:float=10.0`, `jitter_ms:float=2.0`, `clock_drift_ms:float=50.0`, `duplicate_rate:float=0.0`, `n_keys:int=10000`, `zipf_theta:float=0.99`, `frac_crdt:float=0.20`, `frac_business:float=0.10`, `frac_loss_tolerant:float=0.25`, `read_ratio:float=0.5`, `clients_per_node:int=32`, `ops_per_node:int=33334`, `inter_arrival_ms:float=0.1`, `service_us:dict[str,float]` (default_factory : copie de `DEFAULT_SERVICE_US`), `seed:int=42`) ; `config.DEFAULT_SERVICE_US = {"local_write": 20.0, "apply": 15.0, "lww": 11.0, "vector": 62.0, "crdt": 95.0, "business": 380.0}` (valeurs initiales, à recalibrer en Task 12).
- Produces: `core.clocks.Ordering` (Enum : `BEFORE`, `AFTER`, `EQUAL`, `CONCURRENT`) ; `core.clocks.VectorClock` (dict éparse `node_id -> int`) avec `increment(node_id:int) -> None`, `merge(other:VectorClock) -> None`, `compare(other:VectorClock) -> Ordering`, `copy() -> VectorClock`, `score() -> int` (somme), `entries() -> dict[int,int]`, `__eq__` ; `core.clocks.PhysicalClock(sim_now:Callable[[],float], drift_ms:float)` avec `now_ms() -> float` ; `core.clocks.HybridLogicalClock(physical:PhysicalClock)` avec `tick() -> tuple[int,int]` (envoi : `(l, c)`, `l` en ms entier), `receive(remote:tuple[int,int]) -> tuple[int,int]`, `value() -> tuple[int,int]`.

- [ ] **Step 1 : Initialiser le dépôt et le squelette**

Run : `git init -q && mkdir -p core conflict/strategies replication simulation experiments tests results examples && touch core/__init__.py conflict/__init__.py conflict/strategies/__init__.py replication/__init__.py simulation/__init__.py experiments/__init__.py tests/__init__.py`
Écrire `pytest.ini` avec `[pytest]\ntestpaths = tests\n`. Écrire un `README.md` de 10 lignes : objet, commande de test, commande d'expérience (`.venv/bin/python -m experiments.run_experiments --quick`).

- [ ] **Step 2 : Écrire les tests d'horloges**

```python
# tests/test_clocks.py
from core.clocks import VectorClock, Ordering, PhysicalClock, HybridLogicalClock

def test_vector_clock_concurrent_and_causal():
    a, b = VectorClock(), VectorClock()
    a.increment(1); b.increment(2)
    assert a.compare(b) == Ordering.CONCURRENT
    c = a.copy(); c.merge(b); c.increment(1)
    assert a.compare(c) == Ordering.BEFORE and c.compare(a) == Ordering.AFTER
    assert a.compare(a.copy()) == Ordering.EQUAL
    assert c.score() == 3 and c.entries() == {1: 2, 2: 1}

def test_hlc_receive_rule_preserves_causality():
    t = [1000.0]
    phys = PhysicalClock(lambda: t[0], drift_ms=-50.0)   # horloge en retard
    hlc = HybridLogicalClock(phys)
    sent = hlc.receive((1200, 3))                        # message venant du futur
    assert sent > (1200, 3)
    assert hlc.tick() > sent

def test_physical_clock_applies_drift():
    assert PhysicalClock(lambda: 100.0, drift_ms=50.0).now_ms() == 150.0
```

- [ ] **Step 3 : Lancer les tests, vérifier l'échec**

Run : `.venv/bin/python -m pytest tests/test_clocks.py -q`
Attendu : échec `ModuleNotFoundError: core.clocks`.

- [ ] **Step 4 : Implémenter `config.py` et `core/clocks.py`**

HLC : `tick()` → `l = max(l, phys)`, si `l` inchangé `c += 1` sinon `c = 0` ; `receive(remote)` → `l' = max(l, remote.l, phys)`, `c` selon la règle de Kulkarni et al. (si `l' == l == remote.l` : `c = max(c, remote.c) + 1` ; si `l' == l` : `c += 1` ; si `l' == remote.l` : `c = remote.c + 1` ; sinon `c = 0`). `l` est `int(phys_ms)`.

- [ ] **Step 5 : Lancer les tests, vérifier le succès**

Run : `.venv/bin/python -m pytest tests/test_clocks.py -q`
Attendu : `3 passed`.

- [ ] **Step 6 : Commit**

```bash
git add -A && git commit -qm "feat: squelette, configuration et horloges (VC, HLC)"
```

---

### Task 2 : Types d'opération, métadonnées par clé et stockage

**Files:**
- Create: `core/operation.py`, `core/metadata.py`, `core/storage.py`
- Test: `tests/test_storage_metadata.py`

**Interfaces:**
- Consumes: `VectorClock`, `Ordering` (Task 1).
- Produces: `core.operation.OpKind` (Enum : `REGISTER`, `COUNTER_DELTA`, `SET_ADD`, `SET_REMOVE`, `RESERVATION`) ; `core.operation.Strategy` (Enum : `BUSINESS`, `CRDT`, `VECTOR`, `LWW`, `NONE`) ; `core.operation.Outcome` (Enum : `APPLIED`, `STALE`, `MERGED`, `SIGNALED`, `SILENT_LOSS`, `TOLERATED_LOSS`) ; `core.operation.Operation` (dataclass `frozen=True` : `key:str`, `kind:OpKind`, `payload:Any`, `timestamp:tuple[int,int]`, `vector_clock:VectorClock|None`, `source_node:int`, `op_id:tuple[int,int]`, `oracle_vc:VectorClock`) ; `core.operation.Resolution` (dataclass : `version:"Version"`, `strategy:Strategy`, `outcome:Outcome`, `discarded:"Version|None"`, `cpu_ns:int=0`).
- Produces: `core.metadata.DataType` (Enum : `OPAQUE`, `COUNTER`, `SET`, `REGISTER`, `RESERVATION`) ; `core.metadata.KeyMetadata` (dataclass `frozen=True` : `data_type:DataType`, `business_rule:str|None=None`, `causality_required:bool=True`) avec propriétés `is_crdt -> bool` (COUNTER, SET, REGISTER) et `loss_tolerant -> bool` (OPAQUE et non `causality_required`) ; `core.metadata.MetadataManager(table:dict[str,KeyMetadata], default:KeyMetadata)` avec `get(key:str) -> KeyMetadata`.
- Produces: `core.storage.Version` (dataclass : `value:Any`, `timestamp:tuple[int,int]`, `vector_clock:VectorClock|None`, `op_id:tuple[int,int]`, `source_node:int`, `oracle_vc:VectorClock`) ; `core.storage.StorageEngine` avec `get(key) -> Version|None`, `put(key, version:Version) -> None`, `siblings(key) -> list[Version]`, `add_sibling(key, version) -> None`, `clear_siblings(key) -> None`, `snapshot() -> dict[str, tuple]` (par clé : `(repr canonique de value, tuple trié des op_id des siblings)`), `keys() -> set[str]`.

- [ ] **Step 1 : Écrire les tests**

```python
# tests/test_storage_metadata.py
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
```

- [ ] **Step 2 : Vérifier l'échec**

Run : `.venv/bin/python -m pytest tests/test_storage_metadata.py -q` → `ModuleNotFoundError`.

- [ ] **Step 3 : Implémenter les trois modules**

`snapshot()` : pour `value`, utiliser `repr(sorted(...))` si c'est un dict ou un set, sinon `repr(value)` ; les objets CRDT (Task 3) exposent `canonical()` que `snapshot()` appelle s'il existe.

- [ ] **Step 4 : Vérifier le succès** → `2 passed`.

- [ ] **Step 5 : Commit** : `git add -A && git commit -qm "feat: opérations, métadonnées par clé et stockage en mémoire"`

---

### Task 3 : CRDT (G-Counter, PN-Counter, OR-Set, LWW-Register)

**Files:**
- Create: `conflict/strategies/crdt.py`
- Test: `tests/test_crdt.py`

**Interfaces:**
- Produces: classes `GCounter`, `PNCounter`, `ORSet`, `LWWRegister`, chacune avec `merge(other) -> Self` (pur, retourne un nouvel objet), `value()`, `canonical() -> tuple` (représentation hashable triée), `copy()` ; `GCounter.increment(node_id:int, delta:int=1) -> GCounter` (retourne le **delta** à propager, pas l'état) ; `PNCounter.increment(node_id, delta)`, `PNCounter.decrement(node_id, delta)` (idem, retournent un delta) ; `ORSet.add(elem, tag:tuple[int,int]) -> ORSet` (delta), `ORSet.remove(elem) -> ORSet` (delta portant les tags observés en tombstones) ; `LWWRegister.set(value, timestamp:tuple[int,int], node_id:int) -> LWWRegister`.
- Produces: `conflict.strategies.crdt.new_state(data_type:DataType)` → état vide du type ; `conflict.strategies.crdt.check_lattice_properties(samples:list, rng) -> list[str]` (retourne les violations trouvées de commutativité, associativité, idempotence sur des permutations aléatoires ; liste vide = OK).
- Produces: `conflict.strategies.crdt.encoded_size(state) -> int` (octets : voir Task 9, formule documentée ici : G-Counter `4 + 10·entrées`, PN-Counter `2·G`, OR-Set `4 + 12·(tags vivants + tombstones)`, LWW-Register `8 + 2`).

- [ ] **Step 1 : Écrire les tests**

```python
# tests/test_crdt.py
import random
from conflict.strategies.crdt import GCounter, PNCounter, ORSet, LWWRegister, check_lattice_properties, encoded_size

def test_pncounter_concurrent_decrements_both_count():
    a, b = PNCounter(), PNCounter()
    da = a.decrement(1); db = b.decrement(2)
    merged = PNCounter().merge(da).merge(db)
    assert merged.value() == -2
    assert merged.merge(da).value() == -2            # idempotence

def test_orset_add_wins_and_remove_absent_is_noop():
    s = ORSet()
    d_add = s.add("x", tag=(1, 1)); s = s.merge(d_add)
    d_rm_absent = ORSet().remove("y")
    assert s.merge(d_rm_absent).value() == {"x"}
    d_rm = s.remove("x")                              # observe le tag (1,1)
    d_add2 = ORSet().add("x", tag=(2, 1))             # ajout concurrent
    assert s.merge(d_rm).merge(d_add2).value() == {"x"}
    assert s.merge(d_add2).merge(d_rm).value() == {"x"}

def test_lattice_properties_hold_for_all_types():
    rng = random.Random(1)
    samples = [PNCounter().increment(i % 3, i) for i in range(6)] + \
              [ORSet().add(f"e{i}", (i, 1)) for i in range(6)] + \
              [LWWRegister().set(i, (100 + i, 0), i) for i in range(6)]
    assert check_lattice_properties(samples, rng) == []

def test_encoded_size_formulas():
    assert encoded_size(GCounter().increment(1, 1)) == 14
    assert encoded_size(ORSet().add("x", (1, 1))) == 16
```

- [ ] **Step 2 : Vérifier l'échec** → `ModuleNotFoundError`.

- [ ] **Step 3 : Implémenter `conflict/strategies/crdt.py`**

OR-Set : état = `{elem: set(tags)}` + `tombstones: set(tags)` ; `value()` = éléments ayant au moins un tag vivant non tombstone ; `merge` = union des tags et des tombstones. `check_lattice_properties` groupe les échantillons par type puis vérifie sur 50 permutations : `a.merge(b) == b.merge(a)`, `(a.merge(b)).merge(c) == a.merge(b.merge(c))`, `a.merge(a) == a` via `canonical()`.

- [ ] **Step 4 : Vérifier le succès** → `4 passed`.

- [ ] **Step 5 : Commit** : `git commit -qam "feat: CRDT G-Counter, PN-Counter, OR-Set, LWW-Register avec vérification de treillis"` (après `git add -A`).

---

### Task 4 : Stratégies LWW, vecteur dominant et règles métiers

**Files:**
- Create: `conflict/strategies/lww.py`, `conflict/strategies/vector.py`, `conflict/strategies/business.py`
- Test: `tests/test_strategies.py`

**Interfaces:**
- Consumes: `Version`, `Ordering`, `VectorClock`.
- Produces: `lww.resolve_lww(a:Version, b:Version) -> tuple[Version, Version]` (gagnant, perdant ; ordre total sur `(timestamp, source_node)`) ; `vector.resolve_vector(a:Version, b:Version) -> tuple[Version, Version]` (dominance par `vector_clock.compare`, sinon `score()` le plus grand, sinon `source_node` le plus petit) ; `business.Rule = Callable[[Version, Version, dict], tuple[Version, Version]]` ; `business.RULES: dict[str, Rule]` contenant `"loyalty_first"` ; `business.loyalty_first(a, b, ctx)` : la valeur d'une réservation est un dict `{"client": str, "loyalty": bool, "booked_at": tuple[int,int]}` ; membre fidélité gagne, sinon `booked_at` le plus petit, sinon `source_node` le plus petit ; `business.check_commutativity(rule:Rule, samples:list[Version], rng, rounds:int=100) -> list[str]`.

- [ ] **Step 1 : Écrire les tests**

```python
# tests/test_strategies.py
import random
from core.storage import Version
from core.clocks import VectorClock
from conflict.strategies.lww import resolve_lww
from conflict.strategies.vector import resolve_vector
from conflict.strategies.business import RULES, check_commutativity

def _v(val, ts, node, vc=None):
    return Version(val, ts, vc, (node, 1), node, VectorClock())

def test_lww_ties_broken_by_node_independently_of_order():
    a, b = _v("a", (100, 0), 2), _v("b", (100, 0), 1)
    assert resolve_lww(a, b)[0] is b and resolve_lww(b, a)[0] is b

def test_vector_uses_dominance_then_score():
    va, vb = VectorClock(), VectorClock()
    va.increment(1); va.increment(1); vb.increment(2)
    a, b = _v("a", (0, 0), 1, va), _v("b", (0, 0), 2, vb)
    assert resolve_vector(a, b)[0] is a and resolve_vector(b, a)[0] is a
    vc = va.copy(); vc.merge(vb); c = _v("c", (0, 0), 2, vc)
    assert resolve_vector(a, c)[0] is c

def test_loyalty_first_is_commutative_and_prefers_member():
    rule = RULES["loyalty_first"]
    m = _v({"client": "m", "loyalty": True, "booked_at": (200, 0)}, (200, 0), 1)
    n = _v({"client": "n", "loyalty": False, "booked_at": (100, 0)}, (100, 0), 2)
    assert rule(m, n, {})[0] is m and rule(n, m, {})[0] is m
    samples = [_v({"client": str(i), "loyalty": i % 2 == 0, "booked_at": (100 + i % 3, 0)}, (100 + i, 0), i) for i in range(8)]
    assert check_commutativity(rule, samples, random.Random(0)) == []
```

- [ ] **Step 2 : Vérifier l'échec** ; **Step 3 : Implémenter** ; **Step 4 : Vérifier** → `3 passed`.

- [ ] **Step 5 : Commit** : `git add -A && git commit -qm "feat: stratégies LWW, vecteur dominant et règles métiers"`

---

### Task 5 : Détecteur de conflits

**Files:**
- Create: `conflict/detector.py`
- Test: `tests/test_detector.py`

**Interfaces:**
- Produces: `conflict.detector.Decision` (Enum : `APPLY`, `STALE`, `CONFLICT`) ; `conflict.detector.DetectionMode` (Enum : `TIMESTAMP`, `VECTOR`) ; `conflict.detector.ConflictDetector(mode:DetectionMode)` avec `detect(local:Version|None, op:Operation) -> Decision`. `VECTOR` : algorithme 1 de l'article sur `vector_clock` (`local is None` → APPLY ; `local.vc BEFORE op.vc` → APPLY ; `AFTER` ou `EQUAL` → STALE ; `CONCURRENT` → CONFLICT). `TIMESTAMP` : jamais CONFLICT ; APPLY si `(op.timestamp, op.source_node) > (local.timestamp, local.source_node)`, sinon STALE.

- [ ] **Step 1 : Écrire les tests**

```python
# tests/test_detector.py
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
```

- [ ] **Step 2–4 : Échec, implémentation, succès** → `2 passed`.
- [ ] **Step 5 : Commit** : `git add -A && git commit -qm "feat: détecteur de conflits (modes horodatage et vectoriel)"`

---

### Task 6 : Résolveur hybride et configurations forcées

**Files:**
- Create: `conflict/resolver.py`
- Test: `tests/test_resolver.py`

**Interfaces:**
- Consumes: Tasks 2 à 5, `config.Mode`.
- Produces: `conflict.resolver.HybridResolver(metadata:MetadataManager, mode:Mode)` avec `resolve(key:str, local:Version, incoming:Version) -> Resolution` et `strategy_for(key:str) -> Strategy` (sélection pure, algorithme 5 : règle métier → CRDT → `causality_required` → LWW ; en mode forcé : `LWW` → LWW ; `VECTOR` → VECTOR ; `CRDT` → CRDT si `is_crdt` sinon LWW ; `HYBRID` → arbre). `resolve` mesure `cpu_ns` autour de la stratégie seule (pas de la sélection) et remplit `outcome` selon le tableau 5.5 de la spec : CRDT → `MERGED` (valeur = `local.value.merge(incoming.value)`, VC = fusion des deux, op_id = max) ; BUSINESS → gagnant, perdant `SIGNALED` en HYBRID ; VECTOR/LWW → en HYBRID : perdant `SIGNALED`, sauf clé `loss_tolerant` → `TOLERATED_LOSS` ; dans les modes purs → `SILENT_LOSS`. Le `vector_clock` de la version résultante est la fusion des deux VC quand elles existent, de sorte qu'une résolution domine les deux entrées.
- Produces: `HybridResolver.selection_cost_ns(key) -> int` : temps CPU d'un appel à `strategy_for` (pour H2).

- [ ] **Step 1 : Écrire les tests**

```python
# tests/test_resolver.py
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
    hyb = HybridResolver(MM, Mode.HYBRID).resolve("opaque", a, b)
    assert hyb.outcome == Outcome.SIGNALED and hyb.discarded is a
    assert hyb.version.vector_clock.compare(a.vector_clock) == Ordering.AFTER
    assert HybridResolver(MM, Mode.HYBRID).resolve("tol", a, b).outcome == Outcome.TOLERATED_LOSS
    assert HybridResolver(MM, Mode.LWW).resolve("opaque", a, b).outcome == Outcome.SILENT_LOSS
    c = HybridResolver(MM, Mode.HYBRID).resolve("cnt", _v(PNCounter().increment(1, 2), (1, 0), 1), _v(PNCounter().increment(2, 3), (2, 0), 2))
    assert c.outcome == Outcome.MERGED and c.version.value.value() == 5 and c.cpu_ns > 0
```

- [ ] **Step 2–4 : Échec, implémentation, succès** → `2 passed`.
- [ ] **Step 5 : Commit** : `git add -A && git commit -qm "feat: résolveur hybride avec modes forcés et comptabilité des issues"`

---

### Task 7 : File d'événements et réseau simulé

**Files:**
- Create: `simulation/events.py`, `simulation/simnet.py`
- Test: `tests/test_simnet.py`

**Interfaces:**
- Produces: `simulation.events.EventQueue` avec `now -> float` (ms), `schedule(at:float, fn:Callable[[], None]) -> None`, `run() -> None` (exécute jusqu'à épuisement, ordre `(at, seq)`), `pending() -> int`.
- Produces: `simulation.simnet.SimNetwork(cfg:SimConfig, rng:random.Random, queue:EventQueue, deliver:Callable[[int, Operation], None])` avec `broadcast(src:int, op:Operation) -> int` (retourne le nombre de messages émis, hors duplicats), `send(src:int, dst:int, op:Operation) -> None`, `partition(groups:list[set[int]], start:float, end:float) -> None` (messages entre groupes différents dans `[start, end)` retenus puis livrés à `end + latence`), `messages_sent -> int`, `messages_held -> int`. Latence de livraison = `latency_ms + rng.uniform(-jitter_ms, jitter_ms)` ; avec probabilité `duplicate_rate`, une seconde livraison est planifiée à `+ latency_ms`.

- [ ] **Step 1 : Écrire les tests**

```python
# tests/test_simnet.py
import random
from config import SimConfig
from simulation.events import EventQueue
from simulation.simnet import SimNetwork

def _net(duplicate_rate=0.0, jitter=0.0):
    q = EventQueue(); log = []
    cfg = SimConfig(n_nodes=3, latency_ms=10.0, jitter_ms=jitter, duplicate_rate=duplicate_rate)
    net = SimNetwork(cfg, random.Random(0), q, deliver=lambda dst, op: log.append((q.now, dst, op)))
    return q, net, log

def test_broadcast_delivers_to_all_peers_after_latency():
    q, net, log = _net()
    q.schedule(5.0, lambda: net.broadcast(0, "op"))
    q.run()
    assert sorted((t, d) for t, d, _ in log) == [(15.0, 1), (15.0, 2)]

def test_partition_holds_then_releases_messages():
    q, net, log = _net()
    net.partition([{0, 1}, {2}], start=0.0, end=100.0)
    q.schedule(10.0, lambda: net.broadcast(0, "op"))
    q.run()
    assert [(t, d) for t, d, _ in log] == [(20.0, 1), (110.0, 2)]
    assert net.messages_held == 1

def test_duplicates_are_extra_deliveries():
    q, net, log = _net(duplicate_rate=1.0)
    q.schedule(0.0, lambda: net.broadcast(0, "op"))
    q.run()
    assert len(log) == 4
```

- [ ] **Step 2–4 : Échec, implémentation, succès** → `3 passed`.
- [ ] **Step 5 : Commit** : `git add -A && git commit -qm "feat: file d'événements et réseau simulé (latence, gigue, partition, duplicats)"`

---

### Task 8 : Nœud réplique en serveur FIFO et gestionnaire de réplication

**Files:**
- Create: `core/replica_node.py`, `replication/manager.py`, `simulation/metrics.py` (partie compteurs)
- Test: `tests/test_replica_node.py`

**Interfaces:**
- Consumes: Tasks 1 à 7.
- Produces: `simulation.metrics.Metrics` avec compteurs entiers `client_ops`, `reads`, `writes`, `deliveries`, `applied`, `stale`, `conflicts_detected`, `conflicts_true` (oracle), `merged`, `signaled`, `silent_loss`, `tolerated_loss`, `causal_inversions`, `by_strategy: dict[Strategy,int]`, `cpu_ns_by_strategy: dict[Strategy,list[int]]`, `selection_ns: list[int]`, `metadata_bytes: int`, `last_state_change_ms: float`, `last_write_ms: float` ; méthode `record(resolution:Resolution, key:str) -> None` ; `summary() -> dict` (médianes et p95 calculées ici).
- Produces: `core.replica_node.ReplicaNode(node_id:int, cfg:SimConfig, mode:Mode, metadata:MetadataManager, queue:EventQueue, network:SimNetwork, metrics:Metrics, sim_now:Callable[[],float], drift_ms:float)` avec `submit(kind:OpKind, key:str, payload:Any) -> None` (entre dans la file FIFO du nœud), `deliver(op:Operation) -> None` (appelé par le réseau, entre dans la file), `read(key) -> Any` (valeur applicative ; pour un CRDT, `state.value()`), `snapshot() -> dict`, attributs publics `storage: StorageEngine` et `busy_until: float`. Le nœud a une `deque` d'entrées `("local", kind, key, payload)` ou `("remote", op)` ; quand il est libre, il traite la tête à `queue.now`, calcule le temps de service `cfg.service_us[...] / 1000` ms selon ce qui a été fait (`local_write`, `apply`, ou le nom de la stratégie), programme `_done` à `now + service`, et à `_done` enchaîne la suivante.
- Traduction des opérations clientes selon le mode (spec 5.1 et 5.4) : en `LWW` et `VECTOR`, tout devient `OpKind.REGISTER` avec la nouvelle valeur calculée localement (compteur : `local - 1` ou `+ delta` ; ensemble : copie modifiée ; réservation : le dict) ; en `CRDT` et `HYBRID`, une clé `is_crdt` produit un delta CRDT (Task 3) et le nœud fusionne localement avant propagation ; les autres clés comme en `VECTOR` (mais HLC). Horodatage : `LWW` → `(int(physical.now_ms()), 0)` ; autres modes → `hlc.tick()`, et `hlc.receive(op.timestamp)` à chaque réception. `vector_clock` transporté : `LWW` → `None` ; `VECTOR` → VC **dense par nœud** (`node_vc`, incrémentée à chaque écriture locale, fusionnée à chaque réception) ; `CRDT` → VC dense pour les clés non CRDT, `None` pour les clés CRDT ; `HYBRID` → VC **éparse par clé** pour les clés `causality_required` non CRDT (table `key_vc[key]`), `None` pour les clés CRDT et les clés tolérantes. `oracle_vc` : toujours la VC éparse par clé, maintenue dans tous les modes, jamais comptée.
- Produces: `replication.manager.ReplicationManager(node, network)` avec `propagate(op) -> None` (appelle `network.broadcast`) et `on_receive(op) -> None` (appelle `node.deliver`). Simple et explicite, pour rester fidèle à la figure du gestionnaire de réplication.

- [ ] **Step 1 : Écrire les tests**

```python
# tests/test_replica_node.py
import random
from config import SimConfig, Mode
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.operation import OpKind
from core.replica_node import ReplicaNode
from simulation.events import EventQueue
from simulation.simnet import SimNetwork
from simulation.metrics import Metrics

def _pair(mode):
    cfg = SimConfig(n_nodes=2, latency_ms=10.0, jitter_ms=0.0)
    mm = MetadataManager({"cnt": KeyMetadata(DataType.COUNTER)}, default=KeyMetadata(DataType.OPAQUE))
    q = EventQueue(); m = Metrics(); nodes = {}
    net = SimNetwork(cfg, random.Random(0), q, deliver=lambda dst, op: nodes[dst].deliver(op))
    for i in (0, 1):
        nodes[i] = ReplicaNode(i, cfg, mode, mm, q, net, m, sim_now=lambda: q.now, drift_ms=0.0)
    return q, nodes, m

def test_unknown_key_is_applied_without_conflict():
    q, nodes, m = _pair(Mode.HYBRID)
    q.schedule(0.0, lambda: nodes[0].submit(OpKind.REGISTER, "k", "v"))
    q.run()
    assert nodes[1].snapshot() == nodes[0].snapshot()
    assert m.applied == 1 and m.conflicts_detected == 0 and nodes[1].storage.siblings("k") == []

def test_fifo_service_time_delays_processing():
    q, nodes, m = _pair(Mode.HYBRID)
    for i in range(3):
        q.schedule(0.0, lambda: nodes[0].submit(OpKind.REGISTER, "k", 1))
    q.run()
    assert nodes[0].busy_until == 3 * SimConfig().service_us["local_write"] / 1000

def test_concurrent_counter_decrements_lose_in_lww_and_merge_in_hybrid():
    for mode, expected in ((Mode.LWW, 4), (Mode.HYBRID, 3)):
        q, nodes, m = _pair(mode)
        q.schedule(0.0, lambda: nodes[0].submit(OpKind.COUNTER_DELTA, "cnt", 5))     # init
        q.schedule(50.0, lambda: nodes[0].submit(OpKind.COUNTER_DELTA, "cnt", -1))
        q.schedule(50.0, lambda: nodes[1].submit(OpKind.COUNTER_DELTA, "cnt", -1))
        q.run()
        assert nodes[0].snapshot() == nodes[1].snapshot()
        assert nodes[0].read("cnt") == expected
```

- [ ] **Step 2–4 : Échec, implémentation, succès** → `3 passed`.
- [ ] **Step 5 : Commit** : `git add -A && git commit -qm "feat: nœud réplique FIFO, traduction des opérations par mode, métriques de base"`

---

### Task 9 : Cluster, oracle causal, octets de métadonnées et convergence

**Files:**
- Create: `simulation/cluster.py`
- Modify: `simulation/metrics.py` (ajout `metadata_bytes_for(op:Operation, mode:Mode, n_nodes:int) -> int` et inversions)
- Test: `tests/test_cluster.py`

**Interfaces:**
- Produces: `simulation.cluster.Cluster(cfg:SimConfig, mode:Mode, metadata:MetadataManager, seed:int)` avec `cfg`, `nodes: dict[int, ReplicaNode]`, `network`, `queue`, `metrics`, `submit(at_ms:float, node_id:int, kind:OpKind, key:str, payload) -> None`, `partition(groups, start, end)`, `run() -> None`, `converged() -> bool` (tous les `snapshot()` égaux), `convergence_ms(since:float) -> float` (`metrics.last_state_change_ms - since`), `makespan_ms -> float`. Les dérives d'horloge sont tirées une fois : `rng.uniform(-drift, +drift)` par nœud.
- Encodage des octets (documenté en docstring de `metadata_bytes_for`, commun à tous les modes) : identifiant d'opération 10 ; horodatage 8 ; VC dense `8 · n_nodes` ; VC éparse `4 + 10 · entrées` ; delta CRDT `encoded_size(payload)` (Task 3) ; la valeur applicative n'est jamais comptée. Comptés à chaque **message émis** (pas par livraison).
- Inversion causale : dans `ReplicaNode`, quand une décision écarte une version (`STALE` en mode TIMESTAMP, ou perdant d'une résolution), si `discarded.oracle_vc.compare(kept.oracle_vc) == Ordering.AFTER`, incrémenter `causal_inversions`. `conflicts_true` : incrémenté quand `oracle_vc` de l'entrant et du local sont `CONCURRENT`, quel que soit le mode.

- [ ] **Step 1 : Écrire les tests**

```python
# tests/test_cluster.py
import random
from config import SimConfig, Mode
from core.metadata import DataType, KeyMetadata, MetadataManager
from core.operation import OpKind
from simulation.cluster import Cluster

MM = MetadataManager({f"c{i}": KeyMetadata(DataType.COUNTER) for i in range(5)} |
                     {f"s{i}": KeyMetadata(DataType.SET) for i in range(5)},
                     default=KeyMetadata(DataType.OPAQUE))

def _load(cl, rng, n_ops=400, until=2000.0):
    keys = [f"c{i}" for i in range(5)] + [f"s{i}" for i in range(5)] + [f"o{i}" for i in range(10)]
    for _ in range(n_ops):
        k = rng.choice(keys); node = rng.randrange(cl.cfg.n_nodes); t = rng.uniform(0, until)
        if k[0] == "c": cl.submit(t, node, OpKind.COUNTER_DELTA, k, rng.choice([-1, 1]))
        elif k[0] == "s": cl.submit(t, node, rng.choice([OpKind.SET_ADD, OpKind.SET_REMOVE]), k, rng.randrange(4))
        else: cl.submit(t, node, OpKind.REGISTER, k, rng.randrange(100))

def test_all_modes_converge_with_partition_and_duplicates():
    for mode in Mode:
        cfg = SimConfig(n_nodes=8, duplicate_rate=0.2, jitter_ms=2.0)
        cl = Cluster(cfg, mode, MM, seed=7)
        cl.partition([{0, 1, 2, 3}, {4, 5, 6, 7}], start=500.0, end=1500.0)
        _load(cl, random.Random(7))
        cl.run()
        assert cl.converged(), mode
        assert cl.metrics.conflicts_true > 0

def test_duplicates_do_not_change_final_state():
    snaps = []
    for dup in (0.0, 1.0):
        cl = Cluster(SimConfig(n_nodes=3, duplicate_rate=dup, jitter_ms=0.0), Mode.HYBRID, MM, seed=3)
        _load(cl, random.Random(3)); cl.run()
        snaps.append(cl.nodes[0].snapshot())
    assert snaps[0] == snaps[1]

def test_lww_shows_causal_inversions_under_drift_and_hybrid_none():
    results = {}
    for mode in (Mode.LWW, Mode.HYBRID):
        cl = Cluster(SimConfig(n_nodes=3, clock_drift_ms=50.0), mode, MM, seed=11)
        _load(cl, random.Random(11), n_ops=2000); cl.run()
        results[mode] = (cl.metrics.causal_inversions, cl.metrics.silent_loss, cl.metrics.metadata_bytes)
    assert results[Mode.LWW][0] > 0 and results[Mode.HYBRID][0] == 0
    assert results[Mode.LWW][1] > 0 and results[Mode.HYBRID][1] == 0
    assert results[Mode.LWW][2] < results[Mode.HYBRID][2]
```

- [ ] **Step 2–4 : Échec, implémentation, succès** → `3 passed`. Si `converged()` échoue pour un mode, c'est un bug de ce mode (pas du test) : les modes purs doivent converger par ordre total `(timestamp, source_node)` ou par score, et les siblings de l'hybride par ensembles identiques.
- [ ] **Step 5 : Commit** : `git add -A && git commit -qm "feat: cluster simulé, oracle causal, comptage des métadonnées, tests de convergence"`

---

### Task 10 : Charge de travail Zipf et attribution des clés

**Files:**
- Create: `simulation/workload.py`
- Test: `tests/test_workload.py`

**Interfaces:**
- Produces: `simulation.workload.ZipfSampler(n:int, theta:float, rng)` avec `sample() -> int` (rang 0 = le plus chaud ; table cumulative précalculée + bissection) ; `simulation.workload.build_metadata(cfg:SimConfig, rng, hot_counters:bool=False) -> MetadataManager` (clés `"k{i}"`, attribution aléatoire uniforme par `rng.shuffle` des indices ; si `hot_counters`, les compteurs prennent les premiers rangs) ; `simulation.workload.ClientOp` (NamedTuple : `at_ms:float`, `node:int`, `kind:OpKind`, `key:str`, `payload`) ; `simulation.workload.generate(cfg:SimConfig, metadata:MetadataManager, rng, n_nodes:int) -> list[ClientOp]` : `n_nodes · cfg.ops_per_node` opérations, nœud `i % n_nodes`, instant `(i // n_nodes) · cfg.inter_arrival_ms` (arrivée régulière par nœud ; `clients_per_node` n'intervient que dans la documentation de la charge), lecture avec probabilité `read_ratio` (`OpKind` `None` → compté dans `reads`, aucun message), sinon type dérivé de la métadonnée : COUNTER → `COUNTER_DELTA` payload `rng.choice([-1, 1])` ; SET → `SET_ADD`/`SET_REMOVE` payload `rng.randrange(16)` ; RESERVATION → `RESERVATION` payload `{"client": f"c{rng.randrange(1000)}", "loyalty": rng.random() < 0.5, "booked_at": None}` (`booked_at` rempli par le nœud avec son HLC) ; OPAQUE → `REGISTER` payload `rng.randrange(10**6)`.
- Produces: `simulation.workload.apply(cluster:Cluster, ops:list[ClientOp]) -> None`.

- [ ] **Step 1 : Écrire les tests**

```python
# tests/test_workload.py
import random
from collections import Counter
from config import SimConfig
from core.metadata import DataType
from simulation.workload import ZipfSampler, build_metadata, generate

def test_zipf_is_skewed_and_deterministic():
    a = [ZipfSampler(1000, 0.99, random.Random(1)).sample() for _ in range(5000)]
    b = [ZipfSampler(1000, 0.99, random.Random(1)).sample() for _ in range(5000)]
    assert a == b and Counter(a)[0] > 0.05 * len(a)

def test_key_type_proportions():
    cfg = SimConfig(n_keys=10000)
    mm = build_metadata(cfg, random.Random(0))
    types = Counter(mm.get(f"k{i}").data_type for i in range(cfg.n_keys))
    assert types[DataType.COUNTER] == 1000 and types[DataType.SET] == 1000
    assert types[DataType.RESERVATION] == 1000 and types[DataType.OPAQUE] == 7000
    tolerant = sum(mm.get(f"k{i}").loss_tolerant for i in range(cfg.n_keys))
    assert tolerant == 1750

def test_generate_is_deterministic_and_balanced():
    cfg = SimConfig(n_keys=100, ops_per_node=200)
    mm = build_metadata(cfg, random.Random(0))
    ops1 = generate(cfg, mm, random.Random(5), n_nodes=3)
    ops2 = generate(cfg, mm, random.Random(5), n_nodes=3)
    assert ops1 == ops2 and len(ops1) == 600
    assert Counter(o.node for o in ops1) == {0: 200, 1: 200, 2: 200}
```

- [ ] **Step 2–4 : Échec, implémentation, succès** → `3 passed`.
- [ ] **Step 5 : Commit** : `git add -A && git commit -qm "feat: charge Zipf, attribution des types de clés, génération déterministe"`

---

### Task 11 : Scénarios, lanceur d'expériences et agrégation

**Files:**
- Create: `experiments/scenarios.py`, `experiments/run_experiments.py`, `experiments/stats.py`
- Test: `tests/test_experiments.py`

**Interfaces:**
- Produces: `experiments.stats.mean_ci95(values:list[float]) -> tuple[float, float]` (moyenne, demi-largeur Student ; table `t` codée pour ddl 1 à 9, `1.96` au-delà ; `(v, 0.0)` pour un seul élément).
- Produces: `experiments.scenarios.Scenario` (dataclass : `name:str`, `cfg:SimConfig`, `n_nodes:int`, `partition:tuple|None`, `convergence_since:str` = `"last_write"` ou `"partition_end"`, `build_metadata:Callable`, `build_ops:Callable`) ; `experiments.scenarios.reference(n_nodes:int, quick:bool) -> Scenario` ; `s1_counter`, `s2_register`, `s3_set` (3 nœuds, 100 clés d'un seul type, `ops_per_node` = 3334, quick ÷ 10) ; `s4_reservation(quick)` : 1 000 instances (quick : 100), chaque instance = une clé RESERVATION avec deux écritures simultanées depuis deux nœuds, l'une `loyalty=True` ; `s5_partition(quick)` : 5 nœuds, charge de référence, partition `[{0,1,2},{3,4}]` de `t=10 000 ms` à `t=40 000 ms`, `convergence_since="partition_end"` ; `scale(n_nodes, quick)` = `reference`.
- Produces: `experiments.scenarios.semantic_correctness(cluster) -> float` pour S4 : proportion de clés dont la valeur finale sur **toutes** les répliques est la réservation `loyalty=True` (pour CRDT-pur : `None`, non applicable, car la clé est OPAQUE dans ce mode).
- Produces: `experiments.run_experiments.run_one(scenario:Scenario, mode:Mode, rep:int) -> dict` (résultat = `metrics.summary()` + `scenario`, `mode`, `n_nodes`, `rep`, `seed`, `converged`, `convergence_ms`, `makespan_ms`, `sim_throughput_ops_s`, `cpu_throughput_ops_s`, `wall_s`, `semantic_correctness`) ; `run_matrix(names:list[str], modes:list[Mode], sizes:list[int], reps:int, quick:bool, out_dir:Path) -> Path` qui écrit un JSON par exécution et `summary.csv` (une ligne par `(scenario, mode, n_nodes)` : pour chaque métrique numérique, colonnes `<m>_mean` et `<m>_ci95`) ; CLI `python -m experiments.run_experiments [--quick] [--scenarios reference,s1,...] [--sizes 3,8,16,32] [--reps 5] [--out results]`. Les graines : `cfg.seed + rep`, partagées entre modes.

- [ ] **Step 1 : Écrire les tests**

```python
# tests/test_experiments.py
import json
from pathlib import Path
from config import Mode
from experiments.stats import mean_ci95
from experiments.scenarios import reference, s4_reservation
from experiments.run_experiments import run_one, run_matrix

def test_mean_ci95_student():
    m, h = mean_ci95([1.0, 2.0, 3.0, 4.0, 5.0])
    assert m == 3.0 and abs(h - 2.776 * (2.5 ** 0.5) / 5 ** 0.5) < 1e-3

def test_same_seed_gives_identical_simulation_metrics():
    sc = reference(3, quick=True)
    a, b = run_one(sc, Mode.HYBRID, rep=0), run_one(sc, Mode.HYBRID, rep=0)
    skip = {"wall_s", "cpu_throughput_ops_s"} | {k for k in a if k.endswith("_ns_p50") or k.endswith("_ns_p95")}
    assert {k: v for k, v in a.items() if k not in skip} == {k: v for k, v in b.items() if k not in skip}

def test_s4_hybrid_is_fully_correct_and_lww_is_not():
    sc = s4_reservation(quick=True)
    assert run_one(sc, Mode.HYBRID, 0)["semantic_correctness"] == 1.0
    assert run_one(sc, Mode.CRDT, 0)["semantic_correctness"] is None
    assert run_one(sc, Mode.LWW, 0)["semantic_correctness"] < 0.9

def test_run_matrix_writes_summary(tmp_path: Path):
    out = run_matrix(["s1"], [Mode.LWW, Mode.HYBRID], [3], reps=2, quick=True, out_dir=tmp_path)
    rows = (tmp_path / "summary.csv").read_text().splitlines()
    assert len(rows) == 3 and "silent_loss_mean" in rows[0]
    assert len(list(tmp_path.glob("*.json"))) == 4
```

- [ ] **Step 2–4 : Échec, implémentation, succès** → `4 passed`. Vérifier aussi : `.venv/bin/python -m experiments.run_experiments --quick --scenarios reference --sizes 3 --reps 1` termine en moins d'une minute.
- [ ] **Step 5 : Commit** : `git add -A && git commit -qm "feat: scénarios S1-S5, lanceur d'expériences, agrégation IC95"`

---

### Task 12 : Export LaTeX, calibration des temps de service, démo et campagne

**Files:**
- Create: `experiments/export_latex.py`, `experiments/calibrate.py`, `examples/demo_ecommerce.py`
- Modify: `config.py` (valeurs `DEFAULT_SERVICE_US` calibrées), `README.md`
- Test: `tests/test_export.py`

**Interfaces:**
- Produces: `experiments.export_latex.render(summary_csv:Path) -> dict[str, str]` : clés `res_loss`, `strategy_mix`, `res_perf`, `res_scale`, `res_business`, `res_partition` ; chaque valeur = lignes `tabular` prêtes à coller (séparateur décimal virgule `{,}`, espace fine `\,` pour les milliers, `\(\pm\)` pour les IC), dans l'ordre LWW-pur, VC-pur, CRDT-pur, Hybride, la ligne Hybride en gras. CLI `python -m experiments.export_latex results/summary.csv [--table res_loss]`.
- Produces: `experiments.calibrate.main()` : exécute `reference(3, quick=True)` en mode HYBRID et en mode LWW, puis imprime les médianes `cpu_ns_by_strategy` et `local_write`/`apply` converties en µs, sous la forme d'un dict `DEFAULT_SERVICE_US` à coller dans `config.py`.
- Produces: `examples/demo_ecommerce.py` : rejoue l'exemple de la section V (stock = 5, deux décréments concurrents) en LWW et en HYBRID, imprime les états finaux.

- [ ] **Step 1 : Écrire le test**

```python
# tests/test_export.py
from pathlib import Path
from config import Mode
from experiments.run_experiments import run_matrix
from experiments.export_latex import render

def test_render_produces_four_rows_per_table(tmp_path: Path):
    run_matrix(["reference", "s4", "s5"], list(Mode), [3], reps=1, quick=True, out_dir=tmp_path)
    tables = render(tmp_path / "summary.csv")
    for name in ("res_loss", "strategy_mix", "res_perf", "res_business", "res_partition"):
        assert tables[name].count(r"\\") >= 4, name
    assert r"\textbf{Hybride}" in tables["res_loss"] and "{,}" in tables["res_perf"]
```

- [ ] **Step 2–4 : Échec, implémentation, succès** → `1 passed`.

- [ ] **Step 5 : Calibrer et figer les temps de service**

Run : `.venv/bin/python -m experiments.calibrate` ; reporter le dict imprimé dans `config.DEFAULT_SERVICE_US` ; relancer `.venv/bin/python -m pytest -q` → tout vert (le test `test_fifo_service_time_delays_processing` lit la config, il reste valide).

- [ ] **Step 6 : Campagne rapide complète et vérification du déterminisme**

Run : `.venv/bin/python -m experiments.run_experiments --quick --out results/quick && .venv/bin/python -m experiments.run_experiments --quick --out results/quick2 && diff <(cut -d, -f1-40 results/quick/summary.csv) <(cut -d, -f1-40 results/quick2/summary.csv)`
Attendu : les colonnes non CPU sont identiques (adapter la plage de colonnes à l'ordre réel du CSV, les colonnes CPU devant être placées en fin de ligne par `run_matrix`).

- [ ] **Step 7 : Documenter et committer**

Compléter `README.md` : arborescence, commandes (`pytest`, `calibrate`, `run_experiments --quick` puis campagne complète `--reps 5 --sizes 3,8,16,32`, `export_latex`), hypothèses de modélisation (temps de service, dérive, encodage des octets) avec renvoi à la spec.
`git add -A && git commit -qm "feat: export LaTeX, calibration, démo e-commerce, documentation"`

---

### Task 13 : Campagne complète et remontée vers l'article

**Files:**
- Create: `results/full/summary.csv` (généré), `docs/2026-10-16-resultats-campagne.md`

- [ ] **Step 1 : Lancer la campagne complète en arrière-plan**

Run : `.venv/bin/python -m experiments.run_experiments --reps 5 --sizes 3,8,16,32 --out results/full > results/full.log 2>&1`
Attendu : `summary.csv` complet. Si la durée dépasse 2 h, réduire `ops_per_node` d'un facteur 2 via `--ops-per-node` (ajouter l'option) et le noter dans le document de résultats.

- [ ] **Step 2 : Exporter les tableaux**

Run : `.venv/bin/python -m experiments.export_latex results/full/summary.csv > results/full/tables.tex`

- [ ] **Step 3 : Rédiger `docs/2026-10-16-resultats-campagne.md`**

Pour chaque hypothèse H1 à H4 : la mesure obtenue, le verdict (confirmée, nuancée, infirmée) et l'écart avec les valeurs provisoires de `main.tex`. Lister les phrases de l'article à réécrire (résumé, section VII, discussion, conclusion), sans modifier `main.tex` à ce stade.

- [ ] **Step 4 : Commit** : `git add -A && git commit -qm "results: campagne complète 5 répétitions, 3 à 32 nœuds"`
