# Prototype — framework de réplication multi-maître à résolution hybride

Prototype Python (bibliothèque standard uniquement, Python 3.10+) du framework décrit dans
`../article1/version_francaise/main.tex`, en **simulation à événements discrets dans un seul processus**. Il produit les
mesures de la section VII de l'article (tableaux `res_loss`, `strategy_mix`, `res_perf`,
`res_scale`, `res_business`, `res_partition`).

- Conception : `docs/specs/2026-10-16-prototype-simulation-design.md`
- Plan d'implémentation : `docs/plans/2026-10-16-prototype-simulation.md`

## Arborescence

```
config.py                 paramètres de simulation (SimConfig, Mode, temps de service calibrés)
core/clocks.py            horloge vectorielle éparse, horloge physique dérivée, HLC
core/operation.py         Operation, Resolution, OpKind, Strategy, Outcome
core/metadata.py          métadonnées par clé (type, règle métier, causalité requise)
core/storage.py           stockage en mémoire : version courante + siblings (antichaîne)
core/replica_node.py      nœud réplique : serveur FIFO, écriture locale, réception, détection
conflict/detector.py      détecteur de conflits (algorithme 1 : horodatage ou vectoriel)
conflict/resolver.py      moteur hybride (algorithme 5) + modes forcés LWW / VC / CRDT
conflict/strategies/      lww.py, vector.py, crdt.py (G/PN-Counter, OR-Set, LWW-Register), business.py
replication/manager.py    publication vers les pairs, réception
simulation/events.py      file d'événements ; simnet.py : latence, gigue, duplicats, partition
simulation/cluster.py     cluster simulé ; workload.py : charge Zipf ; metrics.py : métriques
experiments/scenarios.py  charge de référence, S1 à S5, balayage en nombre de nœuds
experiments/run_experiments.py  lanceur (JSON par exécution + summary.csv avec IC 95 %)
experiments/export_latex.py     lignes tabular prêtes à coller dans main.tex
experiments/calibrate.py        calibration des temps de service
examples/demo_ecommerce.py      exemple de la section V (stock, décréments concurrents)
tests/                    pytest (treillis CRDT, détection, convergence, déterminisme, comptabilité par écriture)
```

### Propagation anti-entropie

Le mode optionnel `anti_entropy` échange périodiquement des vecteurs de
connaissance et les opérations manquantes avec un nombre borné de pairs.
La configuration utilise `propagation_period_ms` et
`anti_entropy_fanout`, tous deux strictement positifs. Le journal conserve
les opérations par source et complète les préfixes en cas d'arrivée hors ordre.
Une demande est limitée à une session en vol par pair et par initiateur.

Le simulateur garantit la livraison différée après une partition et utilise
un compteur global de livraisons en attente pour arrêter les rondes.
Les journaux et ensembles d'identifiants envoyés restent en mémoire.
Une implémentation distribuée autonome demanderait un mécanisme local de
détection de fin, ainsi qu'une politique de rétention des journaux.

## Commandes

### Interface graphique sous Windows

Depuis CMD, exécuter les lignes séparément.

    cd /d "C:\Users\Sankh\Downloads\correction article\version_francaise\prototype"
    python interface.py

La fenêtre permet de choisir le nombre de nœuds, le nombre de ventes,
la graine et le mode de résolution. Une partition temporaire peut être
simulée. Les résultats affichent le stock de chaque réplique et le stock
attendu, sous la forme d'un graphique et d'un tableau qui indique pour
chaque mode si le stock est exact, décalé ou divergent entre répliques.
La touche Entrée lance la simulation. L'interface utilise Tkinter, inclus dans les installations
standard de Python pour Windows. Si Python n'est pas reconnu, essayer
py interface.py.

#### En-tête institutionnel

L'interface affiche le logo UCAD fourni dans le projet, copié dans
assets/logo-ucad.png, ainsi que le logotype textuel EDMI extrait de la
bannière du site institutionnel https://edmi.ucad.sn/. Le fichier
assets/logo-edmi.png contient le recadrage et assets/banniere-edmi.png
conserve la bannière source. Les images sont chargées localement au
démarrage, sans accès réseau. Si le logotype EDMI est absent, le nom
ED-MI est affiché en texte.

L'en-tête, les paramètres et le tableau des résultats sont définis dans
interface.py. Le test du scénario est disponible dans
tests/test_interface_demo.py.


```bash
uv venv .venv && uv pip install --python .venv/bin/python pytest   # une fois
.venv/bin/python -m pytest -q                                      # tests
.venv/bin/python -m examples.demo_ecommerce                        # démo
.venv/bin/python -m experiments.calibrate                          # temps de service -> config.py
.venv/bin/python -m experiments.run_experiments --quick            # campagne rapide (1/10 du volume, 1 répétition)
.venv/bin/python -m experiments.run_experiments --reps 5 --sizes 3,8,16,32 --out results/full
.venv/bin/python -m experiments.export_latex results/full/summary.csv
```

## Hypothèses de modélisation (à déclarer dans l'article)

- **Réseau simulé** : latence aller simple 10 ms (RTT 20 ms), gigue ±2 ms, diffusion directe à
  tous les pairs ; pendant une partition les messages sont retenus puis livrés au rétablissement.
- **Horloges** : dérive physique tirée dans ±50 ms par nœud. LWW-pur horodate avec l'horloge
  physique seule (LWW classique) ; les autres configurations utilisent un HLC.
- **Temps de service** : chaque nœud est un serveur FIFO ; les coûts par type de traitement
  (`DEFAULT_SERVICE_US`) sont des médianes CPU mesurées une fois puis figées, ce qui rend la
  simulation déterministe.
- **Octets de métadonnées** : taille d'un encodage compact commun (identifiant 10, horodatage 8,
  VC dense 8·N, VC éparse 4 + 10·entrées, delta CRDT selon `crdt.encoded_size`), comptés à
  l'émission ; la valeur applicative n'est jamais comptée.
- **Perte silencieuse** : écriture écartée sans fusion ni sibling ; en VC-pur et CRDT-pur
  l'antichaîne des versions concurrentes est conservée en interne (nécessaire à la convergence)
  mais seule la gagnante est exposée. L'hybride expose les siblings (« conflits signalés »)
  et ne perd que sur les clés déclarées tolérantes (`tolerated_loss`).
- **Deux comptabilités** : les compteurs `conflicts_true`, `silent_loss`, `signaled`, `n_<stratégie>`
  sont comptés **par livraison** (un même conflit compte sur chaque réplique réceptrice, donc
  ils croissent avec N) ; les colonnes `w_*` (`w_conflicted`, `w_lost`, `w_tolerated`, `w_merged`,
  `w_signaled`, `w_incorporated`, `w_inverted`) sont comptées **par écriture** sur l'état final et
  sont indépendantes de N : ce sont elles qu'utilisent les tableaux `res_loss` et `res_partition`.
- **S5** : charge étalée à 1 op/ms par nœud (33 s), partition de 5 s à 35 s ; le scénario vérifie que
  la partition est incluse dans la charge et le résultat rapporte `messages_held`.
- **Provenance** : chaque JSON et chaque ligne de `summary.csv` portent la configuration et le hash git
  du code ; `summary.csv` est réécrit après chaque exécution.
- **Oracle causal** : une horloge vectorielle éparse par clé est maintenue dans tous les modes
  (jamais transmise ni comptée) pour mesurer conflits réels et inversions causales.
- **Latence réseau réelle** : non mesurable ici ; les colonnes CPU (`cpu_*_ns_p50/p95`) donnent
  le coût de traitement par stratégie (fenêtres excluant l'oracle et le simulateur) et
  `busy_fraction` le taux d'occupation simulé des nœuds. `runner_throughput_ops_s` est le débit
  du simulateur lui-même, pas une mesure du système. La phase « réseau réel » (ZeroMQ) reste à faire.
- **Répétitions** : graine `seed + rep`, partagée par les quatre configurations.
