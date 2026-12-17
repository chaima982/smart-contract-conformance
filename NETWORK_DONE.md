# Tâches réseau terminées (Tâche 1 et Tâche 6.3)

Scripts originaux non modifiés ; clés API jamais affichées ni écrites dans les sorties.

## experiments/task1/
- `RESULTS_task1.md` — rapport (chiffres, interprétation, versions, blocs, graines)
- `auction_logs_long.csv`, `extraction_info.json` — extraction, blocs 8 000 000–8 019 999
- `task1_extract_long.py`, `task1_analysis.py` — scripts
- copies : `conformance_alignement.py`, `conformance_alignement_bpmn_csv.py`, `contract.bpmn`, `conversion_contract.pnml`
- `repro_original/` — reproduction des chiffres du mémoire (ancien log, 41 traces)
- `results/` — `task1_results.json`, `shuffle_runs.csv`, `permissive_per_trace.csv`, `shuffled42_strict_ct_per_trace.csv`, `auction_logs_long_shuffled_seed42.csv`

## experiments/task6_3/
- `RESULTS_task6_3.md` — rapport
- `task6_3_extract_augur.py`, `check_code.py`, `getcode_check.json`, `declare_output.txt`
- copies : `extract_original_copy.py`, `declare_check.py` (C→R)
- `augur_extraction/` — raw_logs, decoded_events, declare_results, declare_summary, extraction_quality (.csv), extraction_info.json

## Partagé
- `experiments/net_common.py` — appels Etherscan v2 getLogs (pagination, pauses)
