# Decision Ledger

A local command-line tool that records parcel routing decisions, verifies their original rules and simulates a new policy without rewriting history. Requires Python 3.11+ with SQLite 3.37 or newer. No extra packages are needed.

## Try it in an empty directory containing the script

```sh
python decision_ledger.py routes.db policy v1 2000
python decision_ledger.py routes.db record shipment-1 1750 v1
python decision_ledger.py routes.db policy v2 1500
python decision_ledger.py routes.db audit --proposed v2
python decision_ledger.py routes.db audit
```

The proposed policy moves the parcel from locker to counter. The final audit still verifies the original locker decision. Repeating the same record command returns the saved decision. Reusing the request ID with different inputs fails.

## Interpreting results

The tool returns JSON. The audit separates inconsistencies in historical records from changes projected under the proposed policy. A projected change is not an error. An empty database reports zero checked records.

- 0 means the command completed without a detected inconsistency.
- 1 means the recorded decisions failed verification.
- 2 means an input, environment or database error.

Run `python -m unittest discover -v` to exercise concurrency, failure handling and replay.

[Design decisions](design.md) · [Source](decision_ledger.py) · [Tests](test_decision_ledger.py)
