# Résultats de la campagne de mesures et conséquences pour `main.tex`

Date : 2026-10-18. Code : prototype `Article_CRDT/prototype/` (voir `git log`, hash dans chaque JSON).
Données : `results/full/summary.csv` (référence et S1 à S5 à 3 nœuds, volume complet, 5 répétitions)
et `results/full_scale/summary.csv` (balayage 8 et 16 nœuds à 3 334 opérations par nœud, 5 répétitions ;
le balayage à 32 nœuds a été interrompu à la demande de l'auteur après 2 exécutions LWW-pur, mises de côté
dans `results/partial_32/`). Tableau de bord interactif : https://claude.ai/artifact/FjN5y62qj4Eh4BdKAbhJ58
Tableaux LaTeX : `results/tables.tex` (produits par `experiments/export_latex.py`).

Ce document confronte chaque hypothèse de l'article aux mesures réelles et liste les passages de
`main.tex` à réécrire. **Aucune modification de `main.tex` n'a été faite.**

## 0. Ce qui change de nature par rapport au texte actuel

1. **Les chiffres de la section VII étaient inventés** (blocs `% >>> MESURES À REMPLACER`). Tous
   sont remplacés par des mesures ; plusieurs récits construits autour d'eux ne tiennent plus.
2. **Le banc d'essai est une simulation à événements discrets mono-processus**, pas un cluster de
   conteneurs Docker avec `tc netem` (tableau `tab:testbed` à réécrire entièrement). Les latences
   réseau p50/p95 en millisecondes ne sont donc **pas mesurées** ; elles sont remplacées par des coûts
   CPU par événement et un taux d'occupation simulé. La phase « réseau réel » (ZeroMQ) reste à faire.
3. **Deux comptabilités distinctes** sont rapportées : par écriture (indépendante du nombre de nœuds,
   établie sur l'état final, utilisée pour les pertes) et par événement de résolution (utilisée pour
   le mélange de stratégies). La section « Métriques » doit les définir.
4. **La charge est en boucle ouverte** (arrivées régulières, 4 opérations par milliseconde et par
   nœud), pas « 32 clients en boucle fermée ».

## 1. Charge de référence à 3 nœuds (5 répétitions, ≈ 50 000 écritures par exécution)

| Configuration | Écritures en conflit | Perdues | Tolérées | Fusionnées | Signalées | Incorporées | Inversions | Octets/op | Occupation |
|---|---|---|---|---|---|---|---|---|---|
| LWW-pur | 15 868 (31,7 % des écritures) | 9 902 ± 217 (62 %) | 0 | 0 | 0 | 5 933 | 9 997 | 18 | 11,1 % |
| VC-pur | 15 870 | 8 198 ± 139 (52 %) | 0 | 0 | 0 | 7 642 | 0 | 42 | 11,3 % |
| CRDT-pur | 15 868 | 7 356 ± 1 571 (46 %) | 0 | 3 152 | 0 | 5 336 | 0 | 40 | 11,2 % |
| Hybride | 15 869 | **0** | 1 386 | 3 152 | 7 483 | 3 825 | 0 | 40 | 11,4 % |

Coûts CPU médians (µs) : réception sans conflit 2,3 (LWW) / 6,7 (VC) / 7,8 (CRDT) / 7,8 (hybride) ;
résolution 0,8 / 2,0 / 1,0 / 2,2 ; sélection de stratégie (hybride) 1,1.

Mélange de stratégies de l'hybride (par événement, 27 648 résolutions) : horloges vectorielles
53,0 %, CRDT 19,9 %, LWW 14,9 %, règle métier 12,2 %.

**Taux de conflit : 31,7 % des écritures, non 7,4 %.** Avec Zipf 0,99 sur 10 000 clés, la clé la
plus chaude reçoit un dixième des écritures ; à 12 000 op/s et 10 ms de latence, presque chaque
écriture sur une clé chaude est concurrente d'une autre. Les « 3 700 conflits » de l'article
deviennent ≈ 15 900 écritures en conflit par exécution.

## 2. Verdict hypothèse par hypothèse

### H1 (non-perte) — confirmée sous forme reformulée

- Mesure : 0 écriture perdue pour l'hybride sur les clés non déclarées tolérantes, contre 9 902
  (LWW-pur), 8 198 (VC-pur) et 7 356 (CRDT-pur). Les 1 386 pertes « tolérées » portent sur les
  clés opaques que l'application a explicitement marquées « perte acceptable » (25 % des opaques).
- Mécanisme : 7 483 écritures (47 % des écritures en conflit) sont **signalées** à l'application
  comme versions divergentes, 3 152 (20 %) fusionnées par CRDT, 3 825 incorporées par
  lecture-modification-écriture. L'absence de perte repose donc d'abord sur le signalement.
- À réécrire : H1 (section III) → « aucune perte sur les clés non déclarées tolérantes » ;
  `tab:res_loss` entier (colonnes et valeurs) ; phrase « 1 129 décisions déportées » → 7 483,
  soit 47 % et non 30 % ; `tab:verdict` ligne H1 ; résumé FR/EN ; conclusion (« 30 % des conflits
  déportés » → 47 %).
- Inversions causales : 9 997 pour LWW-pur (dérive ± 50 ms face à 10 ms de latence), **0** pour
  les trois autres. Les « 71 inversions » attribuées à CRDT-pur disparaissent (le HLC et la
  détection vectorielle les excluent par construction) ; la phrase correspondante de la section
  QE1 est fausse et doit être supprimée.

### H2 (coût) — confirmée pour la sélection, non mesurable pour la latence

- Mesure : coût de sélection 1,1 µs par conflit, contre 2,2 µs de résolution médiane et 7,8 µs de
  réception ; soit ≈ 10 % du traitement d'un conflit, non 2,1 %. Le surcoût de l'hybride vient de
  la stratégie choisie (réception 7,8 µs contre 2,3 µs pour LWW-pur, à cause des horloges
  vectorielles et du HLC), pas de l'aiguillage.
- **Non mesuré** : latence p50/p95 en ms, débit en op/s. L'occupation simulée est identique
  (11 %) pour les quatre configurations : à cette charge aucune n'est saturée.
- À réécrire : `tab:res_perf` (nouvelles colonnes : coût réception, coût résolution, occupation,
  convergence) ; « 41 µs médians, 2,1 % » → 1,1 µs, ≈ 10 % ; « 0,2 ms soit 11 % de latence
  médiane, 6,5 % de débit » : **supprimer** (non mesuré) dans la section QE2, la discussion, le
  résumé et la conclusion ; `tab:verdict` ligne H2 : « mesurée en coût CPU, latence réseau non
  mesurée ».

### H3 (passage à l'échelle) — confirmée pour les métadonnées jusqu'à 16 nœuds, infirmée pour le débit

Balayage à charge constante par nœud (3 334 opérations par nœud, 4 op/ms, 5 répétitions).

| Nœuds | LWW-pur | VC-pur | CRDT-pur | Hybride | Écritures en conflit | Occupation (LWW / hybride) |
|---|---|---|---|---|---|---|
| 3 | 18 | 42 | 40 | 40 | 31,7 % | 11 % / 11 % |
| 8 | 18 | 82 | 72,5 | 53,2 | 45,0 % | 26 % / 28 % |
| 16 | 18 | 146 | 124 | 79,8 | 52,8 % | 51 % / 54 % |
| 32 | non mesuré (balayage interrompu) | | | | | |

(Octets de métadonnées par message répliqué, moyenne des 5 répétitions ; l'IC est inférieur à
1 octet partout.)

- **Métadonnées : H3 confirmée.** VC-pur suit exactement 18 + 8·N (dense) ; l'hybride, qui n'encode
  que les entrées non nulles de l'horloge éparse et n'envoie pas d'horloge sur les clés CRDT ou
  tolérantes, passe de 40 à 80 octets entre 3 et 16 nœuds (× 2,0) contre 42 à 146 pour VC-pur
  (× 3,5). L'écart est plus faible que les « facteur 3 contre 11 » de l'article parce que
  l'encodage commun (identifiant 10 + horodatage 8) et l'horloge éparse à 10 octets par entrée
  pèsent lourd à petit N ; les coefficients exacts dépendent de l'encodage choisi (à dire).
- **Débit : non mesuré, et le modèle sature.** Chaque écriture est livrée aux N − 1 autres nœuds,
  donc le travail par nœud croît linéairement avec N à charge cliente constante : l'occupation
  simulée passe de 11 % à 54 % entre 3 et 16 nœuds pour toutes les configurations (LWW-pur
  inclus, dont la réception coûte pourtant 2,1 µs contre 7,4 à 8,7 µs). Le récit « le débit de
  VC-pur cesse de croître au-delà de 16 nœuds alors que l'hybride progresse de 57 % » n'a aucun
  support : les quatre configurations saturent au même endroit, à quelques points près. Le
  tableau `tab:res_scale` doit perdre sa moitié « débit agrégé » ou la remplacer par l'occupation.
- Le taux d'écritures en conflit croît avec N (31,7 % → 52,8 %) : plus de répliques écrivent
  les mêmes clés chaudes dans la même fenêtre de 10 ms.
- La colonne 32 nœuds de `tab:res_scale` reste à mesurer (≈ 2 min par exécution, 20 exécutions) ;
  en attendant, le texte doit dire « de 3 à 16 nœuds ».
- À réécrire : `tab:res_scale` (colonnes débit → occupation ; valeurs), `fig:overhead` (24→256
  et 24→74 remplacés par les valeurs mesurées), le paragraphe QE3 (« facteur 10,7 / 3,1 »,
  « +11 % / +57 % »), `tab:verdict` ligne H3, résumé et conclusion (« facteur 3 contre 11 »).

### H4 (expressivité) — confirmée

- Mesure S4 (1 000 instances × 5 répétitions) : hybride 100 % de résolutions correctes, LWW-pur
  49,1 %, VC-pur 50,0 %, CRDT-pur non applicable. Conforme au tableau `tab:res_business` à un
  chiffre près (49,1 au lieu de 50,2).
- À réécrire : la valeur LWW-pur ; préciser que l'écriture perdante de chaque paire est signalée
  à l'application (1 000 siblings), ce que le texte actuel n'indique pas.

### Scénarios S1 à S3 (validation par branche, 3 nœuds, 100 clés chaudes, ≈ 5 000 écritures)

| Scénario | LWW-pur perdues | VC-pur perdues | CRDT-pur perdues | Hybride perdues / signalées |
|---|---|---|---|---|
| S1 compteurs | 2 238 | 1 910 | 0 (3 526 fusions) | 0 / 0 (3 526 fusions) |
| S2 registres opaques | 2 243 | 1 892 | 2 096 | 0 / 2 719 |
| S3 ensembles | 2 212 | 1 903 | 0 (3 508 fusions) | 0 / 0 (3 508 fusions) |

Ces scénarios n'ont pas de tableau dans l'article ; ils peuvent alimenter une phrase par branche.

### S5 (partition) — convergence confirmée, sans perte pour l'hybride

Protocole mesuré : 5 nœuds, charge de référence étalée à 1 op/ms par nœud (33,3 s, ≈ 83 400
écritures), partition {0,1,2} / {3,4} de 5 s à 30 s, soit 25 s. Environ 150 100 messages sont
retenus pendant la partition puis délivrés à sa levée (identique pour les quatre configurations).

| Configuration | Écritures en conflit | Perdues | Tolérées | Fusionnées | Signalées | Incorporées | Inversions | Convergé |
|---|---|---|---|---|---|---|---|---|
| LWW-pur | 31 998 (38,4 %) | 18 927 ± 248 (59 %) | 0 | 0 | 0 | 11 008 | 8 453 | 5/5 |
| VC-pur | 32 013 | 16 542 ± 129 (52 %) | 0 | 0 | 0 | 13 407 | 0 | 5/5 |
| CRDT-pur | 32 011 | 14 578 ± 2 248 (46 %) | 0 | 6 220 | 0 | 9 560 | 0 | 5/5 |
| Hybride | 32 014 | **0** | 2 939 ± 2 931 | 6 217 | 12 135 | 9 069 | 0 | 5/5 |

- Toutes les configurations convergent (états identiques sur les 5 nœuds en fin d'exécution),
  y compris LWW-pur et VC-pur : la partition ne crée pas de divergence durable, elle crée des
  pertes. Le taux d'écritures en conflit monte de 31,7 % à 38,4 % (25 s d'écritures
  concurrentes non visibles entre les deux côtés).
- **Temps de convergence : non mesurable tel que défini dans l'article.** La charge continue
  3,3 s après la levée de la partition ; le dernier changement d'état survient ≈ 11,7 ms après la
  dernière écriture (une latence de livraison), pour les quatre configurations. Le « temps de
  convergence après partition » de `tab:res_partition` doit être remplacé par cette observation,
  ou mesuré avec une charge interrompue avant la levée (variante à ajouter au prototype si on
  veut la valeur en secondes).
- Les intervalles larges de l'hybride (tolérées ± 2 931) et de CRDT-pur (± 2 248) viennent de la
  loi de Zipf : la clé la plus chaude porte un dixième des écritures et son type (compteur,
  opaque tolérant, …) est tiré au sort à chaque répétition.
- À réécrire : `tab:res_partition` entier (colonnes : écritures en conflit, perdues, signalées,
  fusionnées, convergé ; retirer « temps de convergence » ou le redéfinir) ; le paragraphe S5 de
  la section VII ; toute phrase disant que LWW ou VC « ne convergent pas » après partition.

## 3. Mélange de stratégies : le récit de l'article s'inverse

L'article affirme que la branche CRDT « absorbe près des deux tiers des conflits » (61,4 %) et que
LWW n'est atteint que dans 6,2 % des cas. Mesuré : horloges vectorielles 53 %, CRDT 20 %, LWW 15 %,
règle métier 12 %. Deux raisons : l'attribution des types aux clés est aléatoire uniforme (les
compteurs ne sont pas concentrés sur les clés chaudes), et 70 % des clés sont opaques avec causalité
requise par défaut, donc traitées par la branche vectorielle. Le paragraphe sous `fig:strategy_mix`
et la figure elle-même sont à refaire ; la variante `hot_counters` du prototype permet, si on le
souhaite, une analyse de sensibilité « compteurs chauds » à présenter comme telle.

## 4. Passages de `main.tex` à modifier (liste de travail)

1. Résumé FR et EN : retirer « latence médiane proche », « 11 % / 6 % », « réduit le surcoût … lorsque
   le cluster grandit » (à reformuler selon H3) ; dire « élimine la perte sur les clés non tolérantes,
   au prix du signalement de 47 % des écritures en conflit ».
2. Section III, H1 à H3 : reformuler H1 ; H2 en termes de coût CPU ; H3 inchangée.
3. Section VI, `tab:tests` : 44 tests pytest (unitaires et d'intégration), supprimer « tests de
   performance » et « reprise après panne » ; `tab:env`, listings réseau/SQLite/Redis : indiquer qu'ils
   décrivent la phase réseau non encore réalisée, ou les retirer.
4. Section VII, environnement : remplacer `tab:testbed` par la description du simulateur (latence
   10 ms aller simple, gigue ± 2 ms, dérive ± 50 ms, serveurs FIFO avec temps de service calibrés,
   encodage des métadonnées) et la charge en boucle ouverte.
5. Section VII, métriques : définir les deux comptabilités ; retirer « latence d'écriture p50/p95 » ;
   ajouter « occupation simulée », « coût CPU par événement », « écritures incorporées ».
6. Section VII, résultats : remplacer tous les tableaux par `results/tables.tex` ; réécrire les
   paragraphes QE1 à QE4 et le paragraphe S5 avec les valeurs ci-dessus ; supprimer les 71 inversions
   CRDT ; 7,4 % → 31,7 %.
7. Section VII, menaces à la validité : ajouter la simulation mono-processus (validité externe), la
   sensibilité de l'attribution des types aux clés (IC de CRDT-pur ± 1 571), le fait que
   « signaler » est un transfert et non une résolution (déjà présent, à chiffrer à 47 %).
8. Section VIII, discussion : « 11 % de latence et 6 % de débit » → coûts CPU ; « 41 µs » → 1,1 µs ;
   « 30 % des conflits signalés » → 47 %.
9. Section X, conclusion : mêmes substitutions ; « facteur 3 contre 11 » selon H3 mesurée.
10. Proposition 1 : préciser que « signaler un conflit » (conserver les versions divergentes) est
    une résolution commutative, associative et idempotente, ce qui est ce que le prototype fait.

## 5. Mise à jour du 2026-11-11 : `main.tex` réécrit

La liste de travail ci-dessus a été appliquée à `main.tex` (sauvegarde : `main.tex.bak-2026-11-11`) :
section VII entièrement réécrite (banc d'essai simulé, deux comptabilités, six tableaux et deux figures
aux valeurs mesurées, S1–S3, S5 redéfini, synthèse et menaces), résumés FR/EN, H1 et H2 reformulées,
contributions, tableau des tests (29 unitaires + 15 d'intégration), note sur la phase réseau dans la
section VI, discussion, limites, recommandations, conclusion, remarque sous la proposition 1.
Non compilé : aucun moteur LaTeX n'est installé sur la machine ; vérification limitée à l'équilibre des
environnements et au nombre de colonnes des tableaux. Le balayage à 32 nœuds n'est pas rapporté.
