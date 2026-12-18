# Approach 3: Augur v1, declarative rules

Contract: Augur at `0x75228DcE4D82566d93068A8D5d49435216551599` (compiler v0.4.20, deployed at block 5,926,229), Ethereum main network. One case per order (`orderId`).

## Steps

1. **Reference.** Six rules on the order events, from the event declarations and the life cycle of an order, checked against the deployed code (`contract_sources/`, see `contract_sources/NOTES.md`):
   - R1 `OrderCreated`: amount > 0; R2 `OrderFilled`: filled amount > 0; R3 `OrderCanceled`: refund > 0. Not enforced by the code.
   - R4 at most one `OrderCreated` per order; R5 `OrderFilled` after `OrderCreated`; R6 `OrderCanceled` after `OrderCreated`. Enforced by the code (`CreateOrder`, `Trade`, `CancelOrder`): a violating transaction reverts and leaves no event.
2. **Event log.** `extract_augur_events.py` reads blocks 5,988,149 to 6,029,358 and writes `data/raw_logs.csv` and `data/decoded_events.csv` (9,641 events, all decoded, 1,324 orders). `check_code.py` checks that the bytecode is the same over the whole window (`results/getcode_check.json`).
3. **Conformance checking.** `declare_check.py` evaluates R1–R6 on every order. A rule is *not applicable* to an order when its trigger event is absent, for example when the creation lies before the window.
4. **Control experiment.** `perturbation_r1_r6.py` builds one clean order (P0) and one order per rule that violates it (P1–P6).

Run from the root of the repository (no network, a few seconds each):
```
python approach3_augur/declare_check.py
python approach3_augur/perturbation_r1_r6.py
```

## Results (`results/`)

`declare_summary.csv`: 3,671 applicable checks, 0 violations.

| Rule | Applicable | Violated | Enforced by the code |
|---|---|---|---|
| R1 | 1,115 | 0 | no |
| R2 | 404 | 0 | no |
| R3 | 425 | 0 | no |
| R4 | 1,115 | 0 | yes |
| R5 | 324 | 0 | yes |
| R6 | 288 | 0 | yes |

`perturbation_all_rules.csv`: each violation P1–P6 is caught by its own rule and by no other (`as_expected` is `True` on every line), which shows that the 100% above is not a checker that cannot fail.
