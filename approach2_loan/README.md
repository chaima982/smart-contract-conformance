# Approach 2: loan process, reference model used to generate the contract

The BPMN model `model/demo_running_example.bpmn` (the loan example shipped with Caterpillar) is turned by Caterpillar into the Solidity contract `contract/Oracle_Wrapper.sol`. The contract is run on a local Ganache chain, and its events are checked against the model it was generated from.

## Steps

1. **Reference.** `model/demo_running_example.bpmn` (raw conversion in PM4Py) and `model/demo_running_example_mapped.bpmn`, where the message events 2048 (*Confirmation request sent*) and 64 (*Loan app accepted*) carry a name, so that they match the log.
2. **Event logs.**
   - `data/event_log_original.csv`: first run, 100 cases, 2 variants.
   - `data/event_log_seed2026.csv`: second run by `run_loan_seed2026.js` with seed 2026, 100 cases covering every path (49 accepted, 23 eligible but refused, 28 not eligible), 6 variants. The same run writes `data/state_trace.csv` (the marking of the contract after each transaction) and `data/run_summary.json`.
3. **Conformance checking.** `analyse_loan.py` computes fitness and precision on both logs and checks the order of the events against the marking. `loan_eval.py` compares alignments, token replay and six declarative rules L1–L6 on the same logs (L1 *Assess Elegibility* after both assessments; L2 one *Enter Loan Application*, first; L3 *Confirm Acceptance* after *Confirmation request sent*; L4 exactly one end event; L5 *Loan app accepted* after *Confirm Acceptance*; L6 no activity repeated).
4. **Control experiment.** `loan_eval.py` builds a clean log (the 49 accepted cases in the order of the process) and injects six faults F1–F6.

Run from the root of the repository (no network, a few seconds each):
```
python approach2_loan/analyse_loan.py
python approach2_loan/loan_eval.py
```

## Results (`results/`)

`analysis_results.json`: log fitness on the mapped model 0.6667 (original log, 2 variants) and 0.6807 (seed-2026 log, 6 variants); with the raw model 0.6364 and 0.6767; precision 0.75; no case conforms, because Caterpillar emits the event of *Assess Elegibility* before the end of the second branch (`order_evidence`: 100 of 100 cases). On the seed-2026 log, the 51 cases on a refusal path never emit an end event (rule L4).

`loan_fault_table.csv`: number of the 49 cases flagged by each technique, and the log fitness on the mapped model.

| Fault | Alignments | Token replay | Rules | Fitness (alignments) |
|---|---|---|---|---|
| none (clean) | 0 | 0 | 0 | 1.0 |
| F1 *Assess Elegibility* before a branch ends | 49 | 49 | 49 | 0.8333 |
| F2 *Appraise Property* removed | 49 | 49 | 49 | 0.9091 |
| F3 *Assess Loan Risk* emitted twice | 49 | 49 | 49 | 0.9231 |
| F4 *Loan app accepted* removed | 49 | 49 | 49 | 0.9091 |
| F5 confirmation before the request | 49 | 49 | 49 | 0.8333 |
| F6 accepted without confirmation | 49 | 49 | 49 | 0.9091 |

`loan_fault_injection.json` gives the details, including which rule is violated (`rule_violations`).
