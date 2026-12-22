# Original scripts (approach 3)

- `extract_original.py`: first version of the extraction (1,210 blocks).
- `declare_perturbation.py`: first perturbation test of Section 4.5 (two faulty traces: an `OrderFilled` and an `OrderCanceled` without `OrderCreated`); it covers the precedence rules only. The test of all six rules is `../perturbation_r1_r6.py`.

`declare_perturbation.py` was written for the first version of the rule checker, whose rules were numbered C1–C6; it is kept to document the test reported in the thesis and does not run against the current `declare_check.py` (rules R1–R6). Use `../perturbation_r1_r6.py` to rerun the perturbation test.
