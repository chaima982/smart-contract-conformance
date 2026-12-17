# Tâche 6.3 — Approche 3 (Augur, 0x75228DcE4D82566d93068A8D5d49435216551599)

**Outils** : Python 3.11.9, web3 8.0.0, pandas 3.1.0 (venv `approche3/.venv`) ; Etherscan v2 getLogs (page/offset = 1000, pause 0,25 s).
**Scripts** : originaux non modifiés. Copies : `extract_original_copy.py` (référence), `declare_check.py` (seul changement : C1–C6 renommés R1–R6 ; il lit `task6_3/augur_extraction/`), `task6_3_extract_augur.py` (extension de la plage, même décodage et mêmes formats CSV que `extract.py`), `check_code.py`.

## Contrat (étape 2)
- Etherscan `getsourcecode` : nom du contrat **`Augur`** (et non « Exchange »), compilateur **v0.4.20+commit.3155dd80**. Déployé au **bloc 5 926 229** (création par 0xd82369…4cd6), c'est-à-dire au lancement d'Augur v1 sur le réseau principal. C'est le contrat central qui émet les événements d'Augur v1 (ordres, marchés, jetons, litiges). Il ne s'agit pas du contrat de trading lui-même.
- `eth_getCode` aux blocs 5 926 230, 5 988 149 et 6 029 358 : 15 499 octets, SHA-256 identique (`da4460bc…055d`) → même bytecode sur toute la plage (`getcode_check.json`).

## Plage et extraction (étape 1)
- Plage d'origine 6 008 149–6 009 358 : 162 logs, 4 ordres exécutés, **0** vérification R5 applicable.
- Extension de ±20 000 blocs (une itération) → **5 988 149 – 6 029 358** (41 210 blocs, sous la limite de 200 000 et après le déploiement).
- 9 641 événements bruts, 9 641 décodés → **couverture 100 %** (contrôle raw/décodé : CONSISTENT, 0 doublon). Événements d'ordre : 2 025 (OrderCreated 1 115, OrderFilled 485, OrderCanceled 425) ; **1 324 ordres** distincts (orderId) ; 7 616 événements hors cycle de vie des ordres.

## Règles R1–R6 (étape 3)
| Règle | Description | Applicables | Conformes | Violées | Non applicables |
|---|---|---|---|---|---|
| R1 | OrderCreated : amount > 0 | 1 115 | 1 115 | 0 | 209 |
| R2 | OrderFilled : amountFilled > 0 | 404 | 404 | 0 | 920 |
| R3 | OrderCanceled : tokenRefund ou sharesRefund > 0 | 425 | 425 | 0 | 899 |
| R4 | Au plus un OrderCreated par orderId | 1 115 | 1 115 | 0 | 209 |
| R5 | OrderFilled précédé d'un OrderCreated (même orderId) | **324** | 324 | 0 | 1 000 |
| R6 | OrderCanceled précédé d'un OrderCreated (même orderId) | 288 | 288 | 0 | 1 036 |
| Global | | 3 671 | 3 671 | 0 | 4 273 |

**Violations : aucune.** R5 passe de 0 à 324 vérifications applicables (objectif ≥10). Les 80 ordres exécutés restants (404 − 324) sont « non applicables » : leur création est probablement antérieure au bloc 5 988 149. Ce n'est pas une violation. Taux de 100 % sur les vérifications applicables uniquement ; ce n'est pas une fitness d'alignement PM4Py.

Fichiers : `augur_extraction/{raw_logs,decoded_events,declare_results,declare_summary,extraction_quality}.csv`, `augur_extraction/extraction_info.json`, `declare_output.txt`, `getcode_check.json`.
