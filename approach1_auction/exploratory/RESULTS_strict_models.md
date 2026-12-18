# Tâche 1 — Approche 1 (SaleClockAuction 0xb1690C08E213a35Ed9bAb7B318DE14420FB57d8C)

**Outils** : Python 3.11.9 ; PM4Py 2.7.23.15 + pandas 3.0.6 (venv `approche1_v1/.venv`, analyses) ; web3 8.0.0 + pandas 3.1.0 (venv `approche3/.venv`, extraction uniquement).
**Graines** : mélange 42..51 (`random.Random(seed)`).
**Scripts originaux non modifiés** : copies dans ce dossier (`conformance_alignement.py`, `conformance_alignement_bpmn_csv.py` = copie de `conformance_alignement copy.py`, `contract.bpmn`, `conversion_contract.pnml`).

## Extraction (`task1_extract_long.py` → `auction_logs_long.csv`, `extraction_info.json`)
- Etherscan v2 `getLogs` (page/offset = 1000, pause 0,25 s), décodage avec `approche1_v1/abi.json` ; `resource` = `tx.from` (eth_getTransactionByHash).
- Blocs **8 000 000 – 8 019 999** (2019-06-21 06:55:49 UTC → 2019-06-24 09:43:24 UTC). Une seule fenêtre de 20 000 blocs a suffi.
- 4 561 événements (AuctionCreated 2 467, AuctionSuccessful 1 126, AuctionCancelled 968, aucun Pause/Unpause) ; 3 874 traces ; **565 traces à ≥2 événements** (objectif ≥40) ; 23 variantes.
- Contrôle : les 41 événements de l'ancien `auction_logs.csv` sont tous présents dans le nouveau log.

## Résultats (`task1_analysis.py` → `results/`)
Reproduction préalable du mémoire sur l'ancien log (41 traces) : log fitness 0,99917, précision 60 %, F 75 % — identique (`repro_original/`).

| Log | Modèle | Trace fitness moy. | Log fitness | Précision | F-mesure | Traces conformes |
|---|---|---|---|---|---|---|
| Complet (3 874) | permissif (BPMN dérivé + boucle) | 1,000 | 0,99918 | 0,558 | 0,716 | 3 874 / 3 874 |
| ≥2 événements (565) | permissif | 1,000 | 0,99911 | 0,446 | 0,617 | 565 / 565 |
| Mélangé, 10 graines (565) | permissif | 1,000 ± 0 | 0,99911 ± 0 | – | – | 565 ± 0 |
| Complet | strict pur | 0,094 | 0,181 | 0,352 | 0,239 | 320 / 3 874 |
| ≥2 événements | strict pur | 0,648 | 0,658 | 0,407 | 0,503 | 320 / 565 |
| Mélangé, 10 graines | strict pur | 0,496 ± 0,018 | 0,494 ± 0,015 | – | – | 244,9 ± 11,1 |
| Complet | strict tolérant à la censure | 1,000 | 0,99983 | 0,582 | 0,736 | 3 874 / 3 874 |
| ≥2 événements | strict tolérant à la censure | 1,000 | 0,99991 | 0,527 | 0,690 | 565 / 565 |
| Mélangé, 10 graines | strict tolérant à la censure | 0,966 ± 0,002 | 0,946 ± 0,002 | – | – | 509,9 ± 2,7 |
| Création hors fenêtre (1 682) | permissif | 1,000 | 0,99912 | 0,378 | 0,548 | 1 682 |
| Création hors fenêtre | strict pur | 0,013 | 0,035 | 0,000 | – | 0 |
| Création hors fenêtre | strict tolérant à la censure | 1,000 | 0,99983 | 0,397 | 0,568 | 1 682 |

En moyenne 307,9 ± 9,9 des 565 traces ont réellement changé d'ordre par mélange (`results/shuffle_runs.csv`).

**Modèles stricts** (réseaux de Petri construits à la main) : `idle –AuctionCreated→ on_sale –(AuctionSuccessful|AuctionCancelled)→ idle`, Pause/Unpause en boucles sur les deux places, remise en vente possible. *Strict pur* : départ et fin en `idle`. *Tolérant à la censure* : en plus, τ « déjà en vente avant fromBlock » au départ et τ « encore en vente après toBlock » à la fin — il interdit toujours Created>Created, Successful>Cancelled, etc. (variantes rejetées après mélange : `results/shuffled42_strict_ct_per_trace.csv`).

**Chemin le plus court (étape 5)** : le modèle permissif aligne la trace vide avec un coût de **1** (un seul pas τ : une branche Revert/silencieuse relie le début à la fin, aucune activité visible). Il accepte donc un chemin sans aucun événement. PM4Py calcule la fitness par trace avec `coût // 10000`, donc les pas τ (coût 1) disparaissent → 1,0 pour chaque trace. La log fitness vaut `1 − Σcoûts / Σbwc` et garde ces coûts τ : sur l'ancien log, Σcoûts = 341 (4, 7 ou 14 par trace), Σbwc = 41 × 10 000 + 41 × 1 = 410 041 → **0,99917**. Le 0,08 % manquant n'est donc **pas** une déviation : c'est le coût des transitions silencieuses du modèle.

## Interprétation
1. Le modèle dérivé (Sol2bpmn) donne une fitness de 1 sur 3 874 traces, mais elle reste **strictement identique après mélange de l'ordre** (10/10 graines, écart-type 0). Le modèle ne vérifie donc que l'**existence** d'événements autorisés, pas leur ordre ni l'état du token. La précision baisse sur le grand log (0,60 → 0,56 ; 0,45 sur les traces multi-événements).
2. Une règle d'état minimale (vente/annulation après une création du même token) détecte le mélange : la fitness tombe à 0,49 (strict pur) ou 0,95 (tolérant à la censure, 55 traces en moyenne avec un ordre impossible).
3. Sans tolérance, le modèle strict signale à tort 3 554 traces réelles. Ce ne sont pas des fautes : la création ou la vente tombe hors de la fenêtre de blocs (1 682 traces commencent par Successful/Cancelled ; 183 finissent sur une enchère ouverte). Un modèle à états doit donc modéliser la censure de la fenêtre.
4. Conclusion : l'approche 1 détecte des **activités inconnues du modèle**, mais pas les **violations d'ordre ou d'état**. La log fitness 0,99917 du mémoire est un artefact des coûts τ, pas une mesure d'écart.
