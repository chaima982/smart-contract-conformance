import json
from pathlib import Path

import pandas as pd

from declare_check import (
    ACTIVITY_COL,
    CONSTRAINTS,
    CONFORME,
    NON_CONFORME,
    build_order_cases,
    evaluate_constraint,
)


BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "augur_extraction"
INJECTION_FILE = OUTPUT_DIR / "injected_order_log.csv"
RESULT_FILE = OUTPUT_DIR / "declare_injection_results.csv"


def build_injected_events():
    cases = (
        ("orderfilled_without_created", "OrderFilled", {"amountFilled": 1}),
        (
            "ordercanceled_without_created",
            "OrderCanceled",
            {"tokenRefund": 1, "sharesRefund": 0},
        ),
    )
    rows = []
    for index, (case_id, activity, fields) in enumerate(cases, start=1):
        order_id = "0x" + f"{index:064x}"
        event_args = {"orderId": order_id, **fields}
        rows.append({
            "injection_case": case_id,
            ACTIVITY_COL: activity,
            "event_args": json.dumps(event_args),
            "block_number": index,
            "log_index": 0,
        })
    return pd.DataFrame(rows)


def main():
    events = build_injected_events()
    order_events = build_order_cases(events)
    known_activities = set(order_events[ACTIVITY_COL])

    results = []
    for case_id, group in order_events.groupby("case_id", sort=False):
        activities = group[ACTIVITY_COL].tolist()
        for constraint in CONSTRAINTS:
            status, reason = evaluate_constraint(
                activities,
                constraint,
                known_activities,
                event_rows=group,
                complete_trace=True,
            )
            results.append({
                "injection_case": group["injection_case"].iloc[0],
                "case_id": case_id,
                "order_id": group["order_id"].iloc[0],
                "constraint_id": constraint["id"],
                "description": constraint["description"],
                "status": status,
                "reason": reason,
                "activities": " -> ".join(activities),
            })

    results_df = pd.DataFrame(results)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    order_events.to_csv(INJECTION_FILE, index=False, encoding="utf-8-sig")
    results_df.to_csv(RESULT_FILE, index=False, encoding="utf-8-sig")

    test_expectations = {
        "orderfilled_without_created": {"violation": "C5", "control": "C2"},
        "ordercanceled_without_created": {"violation": "C6", "control": "C3"},
    }
    for case_id, expectation in test_expectations.items():
        for check_type, constraint_id, expected_status in (
            ("violation", expectation["violation"], NON_CONFORME),
            ("control", expectation["control"], CONFORME),
        ):
            checked = results_df[
                (results_df["injection_case"] == case_id)
                & (results_df["constraint_id"] == constraint_id)
            ]
            if len(checked) != 1 or checked.iloc[0]["status"] != expected_status:
                raise RuntimeError(
                    f"{check_type.title()} check {constraint_id} failed for "
                    f"{case_id}; expected {expected_status}."
                )

    case_titles = {
        "orderfilled_without_created": "Filled without creation (C5)",
        "ordercanceled_without_created": "Canceled without creation (C6)",
    }
    print("\n" + "=" * 72)
    print("SYNTHETIC PERTURBATION TEST - CONFORMANCE RESULTS")
    print("=" * 72)
    print("Purpose: verify detection of an order lifecycle event with no creation.")
    print("The injected traces are treated as complete for this test.")

    for case_id, expectation in test_expectations.items():
        case_results = results_df[results_df["injection_case"] == case_id]
        violation = case_results[
            case_results["constraint_id"] == expectation["violation"]
        ].iloc[0]
        control = case_results[
            case_results["constraint_id"] == expectation["control"]
        ].iloc[0]
        activities = violation["activities"]

        print(f"\nTEST: {case_titles[case_id]}")
        print(f"  Observed events : {activities}")
        print(
            f"  Rule under test : {violation['constraint_id']} - "
            f"{violation['description']}"
        )
        print(f"  Verdict         : {violation['status']}")
        print(f"  Problem         : {violation['reason']}")
        print(
            f"  Control check   : {control['constraint_id']} "
            f"{control['status']} - {control['description']}"
        )

    print("\nINTERPRETATION")
    print("- NON-COMPLIANT: the injected lifecycle violation was detected.")
    print("- COMPLIANT control: the test event's own data is valid.")
    print("- NOT APPLICABLE: the rule does not concern this event in this case.")
    print(f"\nInjected log : {INJECTION_FILE}")
    print(f"Full results : {RESULT_FILE}")


if __name__ == "__main__":
    main()
