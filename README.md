# Conformance Checking of Smart Contracts Using On-Chain Event Logs: experiments

These are the scripts, models, logs and results of a Research Master's thesis in Computer Science (ISIMM, 2026). They implement three ways of checking a smart contract against an expected behaviour:
1. a BPMN model derived from Solidity code, aligned with the contract's events (ERC-721 `SaleClockAuction`, Ethereum main network);
2. a BPMN model from which Caterpillar generates contracts (the loan example shipped with Caterpillar, local Ganache chain);
3. six declarative rules R1–R6 on the order events of Augur v1 (Ethereum main network).

Each approach comes with a control experiment that shows whether the check can fail: shuffle test, fault injection, or rule perturbation.

## Content

| Folder | Content |
|---|---|
| `task1/` | Approach 1: auction extraction over blocks 8,000,000–8,019,999 (4,561 events, 3,874 traces), alignments, shuffle test (seeds 42–51), state-rule models |
| `task2/` | Approach 2: fault-injection results on the loan log |
| `task3_4/` | Approach 2: loan run with seed 2026 covering all paths, marking after each transaction, model with mapped event labels |
| `task5/` | Approach 2: alignments vs token replay vs rules (empty folder; the code is `loan_eval.py` at the root) |
| `loan_eval.py` | Alignments (raw and mapped model), token replay and rules on the loan logs and the faulty logs |
| `task6_1_2/` | Approach 3: verified sources of the deployed Augur v1 contracts (from Etherscan), registry look-ups, notes on what the code enforces |
| `task6_3/` | Approach 3: Augur extraction over blocks 5,988,149–6,029,358 (9,641 events, 1,324 orders), rule check, bytecode check |
| `task6_4/` | Approach 3: perturbation test for each rule R1–R6 |
| `task8/` | Sol2bpmn on 10 OpenZeppelin 4.9.6 contracts |
| `pm4py_bug/` | Minimal reproduction of the BPMN → Petri net difference between PM4Py 2.7.23.11 and 2.7.23.15 |
| `net_common.py` | Shared helpers for the Etherscan / RPC calls |

Every result folder holds its outputs next to its scripts (`RESULTS_*.md`, `*.json`, `*.csv`).

## Dependencies outside this repository
This repository contains the `experiments` folder of the thesis project only. Several scripts also read files from sibling folders of that project, which are **not included here**:
- `approche1_v1/`: `Sol2bpmn.py`, `abi.json`, the auction model;
- `approche2/`: `demo_running_example.bpmn`, `event_log.csv`, Caterpillar contracts, `node_modules`;
- `approche3/`: `declare_check.py`.

## Secrets (API keys)
No key is stored in this repository.
- The network scripts read `ETHERSCAN_API_KEY` and `ETH_RPC_URL` from `approche3/.env`. That file must never be committed. Create your own:
  ```
  ETHERSCAN_API_KEY=<your key>
  ETH_RPC_URL=<an Ethereum archive RPC endpoint>
  ```
- The original extraction script `approche1_v1/extract.py` reads the Alchemy key from the environment variable `ALCHEMY_API_KEY`:
  ```
  export ALCHEMY_API_KEY=<your key>          # bash
  $env:ALCHEMY_API_KEY="<your key>"          # PowerShell
  ```

## Versions
- **Analyses:** Python 3.11.9 with pm4py 2.7.23.15, pandas 3.0.6, numpy 2.4.6, scipy 1.17.1, networkx 3.6.1, lxml 6.1.3, matplotlib 3.11.2.
- **Extraction (main network):** Python 3.11.9 with web3 8.0.0, pandas 3.1.0, requests 2.34.2, python-dotenv 1.2.4.
- **`task3_4/analyse_loan.py`:** also run with Python 3.12.16 and pandas 3.1.2.
- **Approach 2 (Node.js):** Node.js 22.23.5, web3.js 1.10.4, solc 0.4.26, Ganache 7.9.2, Caterpillar commit `2714d27b549f1249341c2a1bff8f26b6224c5614`.
- See `requirements.txt`.

All alignment results use **PM4Py 2.7.23.15**. Version 2.7.23.11 converts the loan model differently (see `pm4py_bug/`).

## How to re-run
Paths are relative to the project root. Use a virtual environment with the analysis versions (A) or the extraction versions (E).

| Step | Command | Env. | Network |
|---|---|---|---|
| Auction extraction | `python experiments/task1/task1_extract_long.py` | E | yes |
| Auction alignments, shuffle test | `python experiments/task1/task1_analysis.py` | A | no |
| Loan run, all paths (seed 2026) | `node experiments/task3_4/run_loan_v2.js` (needs Ganache 7.9.2; the script expects it under `$HOME/gw/node_modules`, so adapt the path) | Node | no |
| Loan analysis | `python experiments/task3_4/analyse_loan.py` | A | no |
| Loan: three techniques, fault injection | `python experiments/loan_eval.py` | A | no |
| Augur extraction | `python experiments/task6_3/task6_3_extract_augur.py` | E | yes |
| Augur rules | `python experiments/task6_3/declare_check.py` | A or E | no |
| Augur bytecode check | `python experiments/task6_3/check_code.py` | E | yes |
| Rule perturbation | `python experiments/task6_4/perturbation_r1_r6.py` | A or E | no |
| Sol2bpmn on OpenZeppelin | `python experiments/task8/run_sol2bpmn.py` | A | no |
| Augur deployed sources | `python experiments/task6_1_2/fetch_src.py approche3/.env <address> <out.sol>`, `lookup.py`, `slots.py` (same `.env` argument) | E | yes |
| PM4Py version difference | `python experiments/pm4py_bug/repro_pm4py_bpmn.py approche2/demo_running_example.bpmn approche2/event_log.csv` | A, then pm4py 2.7.23.11 | no |

Random choices use fixed seeds: 42–51 for the shuffle test, 2026 for the loan runs and the fault injection. Main-network extractions depend on the API provider; the block ranges are given above.

## Licence
MIT, see `LICENSE`.
