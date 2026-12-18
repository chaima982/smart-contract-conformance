# Approach 1: auctions, reference model derived from the code

Contract: `SaleClockAuction` (CryptoKitties) at `0xb1690C08E213a35Ed9bAb7B318DE14420FB57d8C`, Ethereum main network.

## Steps

1. **Reference.** Sol2bpmn (`../sol2bpmn/Sol2bpmn.py`) converts `data/SaleClockAuction.sol` into the BPMN model `data/contract.bpmn` (Petri net: `data/conversion_contract.pnml`). This model is called *permissive* in the thesis: it says which events the code can emit, not in which order.
2. **Event log.** `extract_auction_events.py` reads the events `AuctionCreated`, `AuctionSuccessful` and `AuctionCancelled` of blocks 8,000,000 to 8,019,999 (21 to 24 June 2019) with Etherscan `getLogs`, decodes them with `data/abi.json`, and writes `data/auction_logs_long.csv`: 4,561 events, one case per `tokenId`, giving 3,874 traces, of which 565 have two events or more. `data/auction_logs_first_window.csv` is the first, shorter log (41 events).
3. **Conformance checking.** `thesis_figures.py` aligns the log with two models in PM4Py 2.7.23.15: the permissive model, and a hand-written *state rule* (a sale or a cancellation needs an open creation of the same token).
4. **Control experiment.** The same script runs the shuffle test (seeds 42–51) and injects four faults F1–F4.

Run from the root of the repository: `python approach1_auction/thesis_figures.py` (about 15 s, no network).

## Results (`results/`)

`thesis_results.json`, key by key:

| Key | Meaning | Value |
|---|---|---|
| `permissive/all` | permissive model, 3,874 traces | 3,874 fitting; log fitness 0.9992; precision 0.5577 |
| `permissive/multi` | permissive model, the 565 traces with two events or more | 565 fitting; log fitness 0.9991; precision 0.4458 |
| `permissive/multi_shuffled` | same 565 traces, events shuffled inside each trace, mean over 10 seeds | 1.0 (std 0) |
| `state_rule/multi` | state rule, 565 traces in their real order | average trace fitness 0.8263 (356 fitting) |
| `state_rule/multi_shuffled` | state rule, shuffled traces, mean over 10 seeds | 0.7502 (std 0.0083) |
| `left_truncated_traces` | traces whose first event is a sale or a cancellation (creation before the window) | 1,682 |
| `empty_trace_on_permissive` | alignment of an empty trace with the permissive model | cost 1, 0 visible steps |

`fault_injection_results.csv`: four faults injected in the 356 multi-event traces that fit the state rule; number of traces flagged by each check.

| Fault | Permissive model | State rule | Rules |
|---|---|---|---|
| none (clean) | 0 | 0 | 0 |
| F1 sale or cancellation moved before the creation | 0 | 356 | 356 |
| F2 creation removed | 0 | 356 | 356 |
| F3 creation duplicated | 0 | 0 | 356 |
| F4 end event duplicated | 0 | 356 | 356 |

## `exploratory/`

An earlier analysis (`strict_models_analysis.py`) compared the permissive model with two other strict models on the same log. It is kept for transparency; the thesis does not use its figures.
