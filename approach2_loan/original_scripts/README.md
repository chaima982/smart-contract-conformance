# First run of approach 2 (Section 4.4)

- `extract.js`: runs the 100 loan cases on Ganache (acceptance path only) and writes `event_log.csv`. The resulting log is `../data/event_log_original.csv`.
- `conformance.py`: aligns `event_log.csv` with `demo_running_example.bpmn` (raw conversion in PM4Py) and writes `conformance_results.csv` and `conformance_summary.csv` (cost 40001 per case, fitness 63.64% with PM4Py 2.7.23.15).

To rerun the alignment without Ganache:

```
cd approach2_loan/original_scripts
cp ../data/event_log_original.csv event_log.csv
cp ../model/demo_running_example.bpmn .
python conformance.py
```

The corrected analysis (mapped model, precision, marking, seed-2026 run) is `../analyse_loan.py`.
