"""Approach 3: check the six declarative rules R1-R6 on the Augur order events (data/decoded_events.csv).
Writes results/declare_results.csv (one row per order and rule), results/declare_summary.csv and
results/extraction_quality.csv.
Run:  python approach3_augur/declare_check.py"""
import ast
import json
from collections import Counter
from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parent
INPUT_FILE = BASE_DIR / "data" / "decoded_events.csv"
RAW_FILE = BASE_DIR / "data" / "raw_logs.csv"
CHECKPOINT_FILE = BASE_DIR / "data" / "checkpoint.json"
OUTPUT_FILE = BASE_DIR / "results" / "declare_results.csv"
SUMMARY_FILE = BASE_DIR / "results" / "declare_summary.csv"
QUALITY_FILE = BASE_DIR / "results" / "extraction_quality.csv"

CASE_COL = "case_id"
ACTIVITY_COL = "activity"

# Business-rule traces are grouped by orderId because an order can be created,
# filled, or canceled across separate transactions.
CONSTRAINTS = [
    {
        "id": "R1",
        "type": "event_positive_fields",
        "activities": ("OrderCreated",),
        "fields": ("amount",),
        "description": "A created order must have a strictly positive amount",
    },
    {
        "id": "R2",
        "type": "event_positive_fields",
        "activities": ("OrderFilled",),
        "fields": ("amountFilled",),
        "description": "A filled order must have a strictly positive filled amount",
    },
    {
        "id": "R3",
        "type": "event_at_least_one_positive_fields",
        "activities": ("OrderCanceled",),
        "fields": ("tokenRefund", "sharesRefund"),
        "description": "Cancellation must refund tokens or shares",
    },
    {
        "id": "R4",
        "type": "event_at_most_once",
        "activities": ("OrderCreated",),
        "description": "An order ID must have at most one OrderCreated event",
    },
    {
        "id": "R5",
        "type": "event_preceded_by",
        "activities": ("OrderFilled",),
        "preceding_activity": "OrderCreated",
        "description": "An observed fill must be preceded by creation of the same order",
    },
    {
        "id": "R6",
        "type": "event_preceded_by",
        "activities": ("OrderCanceled",),
        "preceding_activity": "OrderCreated",
        "description": "An observed cancellation must be preceded by creation of the same order",
    },
]

ORDER_ACTIVITIES = {"OrderCreated", "OrderFilled", "OrderCanceled"}

CONFORME = "COMPLIANT"
NON_CONFORME = "NON-COMPLIANT"
NON_APPLICABLE = "NOT APPLICABLE"


def required_activities(constraint):
    """Return the event labels used by a supported constraint."""
    constraint_type = constraint.get("type")
    if constraint_type in {
        "event_positive_fields",
        "event_at_least_one_positive_fields",
        "event_nonzero_bytes32_fields",
        "event_at_most_once",
        "event_preceded_by",
    }:
        activities = constraint.get("activities", ())
    elif constraint_type == "existence":
        activities = (constraint.get("activity"),)
    elif constraint_type in {"not_coexistence", "response"}:
        activities = constraint.get("activities", ())
        if len(activities) != 2:
            raise ValueError(
                f"Constraint {constraint.get('id')} must define "
                "exactly two activities."
            )
    else:
        raise ValueError(
            f"Unknown constraint type: {constraint_type}"
        )

    if any(not isinstance(activity, str) or not activity for activity in activities):
        raise ValueError(
            f"Missing or invalid activity in constraint "
            f"{constraint.get('id')}."
        )
    return activities


def _event_arguments(row):
    raw_arguments = row.get("event_args")
    if pd.isna(raw_arguments):
        raise ValueError(
            f"Missing arguments for event {row.get(ACTIVITY_COL)}."
        )
    try:
        arguments = json.loads(raw_arguments)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"Invalid JSON arguments for event "
            f"{row.get(ACTIVITY_COL)}."
        ) from exc
    if not isinstance(arguments, dict):
        raise ValueError(
            f"Arguments for {row.get(ACTIVITY_COL)} must be a JSON object."
        )
    return arguments


def _positive_integer(value, field, activity):
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"Expected an integer for {activity}.{field}, got {value!r}."
        ) from exc
    return number > 0


def _is_nonzero_bytes32(value, field, activity):
    try:
        if isinstance(value, bytes):
            decoded = value
        elif isinstance(value, str) and value.startswith(("b'", 'b"')):
            decoded = ast.literal_eval(value)
        elif isinstance(value, str) and value.startswith("0x"):
            decoded = bytes.fromhex(value[2:])
        else:
            raise ValueError
    except (SyntaxError, ValueError) as exc:
        raise ValueError(
            f"Invalid bytes32 value for {activity}.{field}: {value!r}."
        ) from exc

    if not isinstance(decoded, bytes) or len(decoded) != 32:
        raise ValueError(
            f"{activity}.{field} must contain exactly 32 bytes."
        )
    return any(decoded)


def parse_order_id(event_args):
    """Return a normalized 0x-prefixed orderId from decoded ABI arguments."""
    try:
        arguments = json.loads(event_args)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid JSON arguments for an order event.") from exc
    if not isinstance(arguments, dict) or "orderId" not in arguments:
        raise ValueError("Missing orderId field in an order event.")

    value = arguments["orderId"]
    try:
        if isinstance(value, bytes):
            decoded = value
        elif isinstance(value, str) and value.startswith(("b'", 'b"')):
            decoded = ast.literal_eval(value)
        elif isinstance(value, str) and value.startswith("0x"):
            decoded = bytes.fromhex(value[2:])
        else:
            raise ValueError
    except (SyntaxError, ValueError) as exc:
        raise ValueError(f"Invalid orderId: {value!r}.") from exc

    if not isinstance(decoded, bytes) or len(decoded) != 32:
        raise ValueError("orderId must contain exactly 32 bytes.")
    if not any(decoded):
        raise ValueError("orderId is zero; an order case cannot be created.")
    return "0x" + decoded.hex()


def build_order_cases(events):
    """Filter order events and group them by the ABI orderId, not tx hash."""
    required = {ACTIVITY_COL, "event_args"}
    missing = required - set(events.columns)
    if missing:
        raise ValueError(
            f"Missing columns required to build order cases: {sorted(missing)}"
        )

    orders = events[events[ACTIVITY_COL].isin(ORDER_ACTIVITIES)].copy()
    if orders.empty:
        orders["order_id"] = pd.Series(dtype=str)
        orders["case_id"] = pd.Series(dtype=str)
        return orders

    orders["order_id"] = orders["event_args"].map(parse_order_id)
    orders["case_id"] = orders["order_id"]
    sort_cols = ["case_id"]
    for column in ("block_number", "log_index"):
        if column in orders.columns:
            sort_cols.append(column)
    return orders.sort_values(sort_cols, kind="stable")


def evaluate_constraint(
    activities,
    constraint,
    known_activities,
    event_rows=None,
    complete_trace=False,
):
    """Return the verdict and reason, distinguishing inactive rules."""
    required = required_activities(constraint)
    absent_from_log = [name for name in required if name not in known_activities]
    if absent_from_log:
        return (
            NON_APPLICABLE,
            "Activity/activities missing from the extraction: "
            + ", ".join(absent_from_log),
        )

    constraint_type = constraint["type"]
    if constraint_type.startswith("event_"):
        if event_rows is None:
            raise ValueError(
                f"Event rows are required for "
                f"{constraint.get('id')}."
            )
        selected = event_rows[
            event_rows[ACTIVITY_COL].isin(required)
        ]
        if selected.empty:
            return (
                NON_APPLICABLE,
                "No event covered by this rule exists for this order.",
            )

        if constraint_type == "event_at_most_once":
            if len(selected) > 1:
                return (
                    NON_CONFORME,
                    f"{constraint['activities'][0]} occurs "
                    f"{len(selected)} times for this orderId.",
                )
            return CONFORME, ""

        if constraint_type == "event_preceded_by":
            preceding = constraint["preceding_activity"]
            positions = [
                index for index, activity in enumerate(activities)
                if activity == preceding
            ]
            if not positions:
                if complete_trace:
                    activity = constraint["activities"][0]
                    return (
                        NON_CONFORME,
                        f"{activity} is not preceded by {preceding} "
                        "in this complete order trace.",
                    )
                return (
                    NON_APPLICABLE,
                    f"{preceding} is not present in the extracted blocks for "
                    "this order; it may have been created before the extraction period.",
                )
            preceding_position = min(positions)
            for index, activity in enumerate(activities):
                if activity in required and index < preceding_position:
                    return (
                        NON_CONFORME,
                        f"{activity} occurs before {preceding} for this orderId.",
                    )
            return CONFORME, ""

        for _, row in selected.iterrows():
            activity = row[ACTIVITY_COL]
            arguments = _event_arguments(row)
            fields = constraint.get("fields", ())
            missing_fields = [field for field in fields if field not in arguments]
            if missing_fields:
                raise ValueError(
                    f"Missing field(s) in {activity}: "
                    f"{', '.join(missing_fields)}."
                )

            if constraint_type == "event_positive_fields":
                invalid = [
                    field for field in fields
                    if not _positive_integer(arguments[field], field, activity)
                ]
                if invalid:
                    return (
                        NON_CONFORME,
                        f"{activity} must have a positive value for: "
                        + ", ".join(invalid),
                    )
            elif constraint_type == "event_at_least_one_positive_fields":
                if not any(
                    _positive_integer(arguments[field], field, activity)
                    for field in fields
                ):
                    return (
                        NON_CONFORME,
                        f"{activity} must have at least one positive refund "
                        f"among: {', '.join(fields)}.",
                    )
            elif constraint_type == "event_nonzero_bytes32_fields":
                invalid = [
                    field for field in fields
                    if not _is_nonzero_bytes32(arguments[field], field, activity)
                ]
                if invalid:
                    return (
                        NON_CONFORME,
                        f"{activity} must have a non-zero identifier for: "
                        + ", ".join(invalid),
                    )
        return CONFORME, ""

    if constraint_type == "existence":
        activity = constraint["activity"]
        if activity in activities:
            return CONFORME, ""
        return NON_CONFORME, f"{activity} does not occur in this case."

    if constraint_type == "not_coexistence":
        first, second = constraint["activities"]
        has_first = first in activities
        has_second = second in activities
        if not has_first and not has_second:
            return NON_APPLICABLE, "Neither activity activates this rule."
        if has_first and has_second:
            return NON_CONFORME, f"{first} and {second} coexist in this case."
        return CONFORME, ""

    antecedent, consequent = constraint["activities"]
    if antecedent not in activities:
        return NON_APPLICABLE, f"{antecedent} does not occur in this case."

    for index, activity in enumerate(activities):
        if activity == antecedent and consequent not in activities[index + 1:]:
            return (
                NON_CONFORME,
                f"An occurrence of {antecedent} is not followed by {consequent}.",
            )
    return CONFORME, ""


def _event_key(transaction_hash, log_index):
    if pd.isna(transaction_hash) or pd.isna(log_index):
        return None

    tx_hash = str(transaction_hash).strip().lower()
    index_text = str(log_index).strip()
    if not tx_hash or not index_text:
        return None

    try:
        index = int(index_text, 16) if index_text.lower().startswith("0x") else int(index_text)
    except ValueError:
        return None
    return tx_hash, index


def extraction_quality(raw_file=RAW_FILE, decoded_file=INPUT_FILE):
    """Compare raw and decoded events by transaction hash and log index."""
    raw_path = Path(raw_file)
    decoded_path = Path(decoded_file)
    if not raw_path.exists():
        return {"status": "UNAVAILABLE", "reason": f"File not found: {raw_path.name}"}

    raw = pd.read_csv(raw_path)
    decoded = pd.read_csv(decoded_path)
    raw_required = {"transactionHash", "logIndex"}
    decoded_required = {"transaction_hash", "log_index"}
    if raw_required - set(raw.columns):
        raise ValueError(
            f"Missing columns in {raw_path.name}: "
            f"{sorted(raw_required - set(raw.columns))}"
        )
    if decoded_required - set(decoded.columns):
        raise ValueError(
            f"Missing columns in {decoded_path.name}: "
            f"{sorted(decoded_required - set(decoded.columns))}"
        )

    raw_keys = [
        _event_key(tx, index)
        for tx, index in zip(raw["transactionHash"], raw["logIndex"])
    ]
    decoded_keys = [
        _event_key(tx, index)
        for tx, index in zip(decoded["transaction_hash"], decoded["log_index"])
    ]
    raw_counter = Counter(key for key in raw_keys if key is not None)
    decoded_counter = Counter(key for key in decoded_keys if key is not None)
    matched = sum((raw_counter & decoded_counter).values())
    raw_missing = sum((raw_counter - decoded_counter).values())
    decoded_orphan = sum((decoded_counter - raw_counter).values())
    raw_duplicates = sum(count - 1 for count in raw_counter.values() if count > 1)
    decoded_duplicates = sum(
        count - 1 for count in decoded_counter.values() if count > 1
    )
    invalid_keys = sum(key is None for key in raw_keys + decoded_keys)
    raw_count = len(raw)
    coverage = matched / raw_count if raw_count else None
    has_discrepancies = any(
        (raw_missing, decoded_orphan, raw_duplicates, decoded_duplicates, invalid_keys)
    )

    return {
        "status": "CHECK REQUIRED" if has_discrepancies else "CONSISTENT",
        "raw_events": raw_count,
        "decoded_events": len(decoded),
        "matched_events": matched,
        "raw_not_decoded": raw_missing,
        "decoded_without_raw": decoded_orphan,
        "raw_duplicates": raw_duplicates,
        "decoded_duplicates": decoded_duplicates,
        "invalid_identifiers": invalid_keys,
        "coverage": coverage,
    }


def _format_rate(numerator, denominator):
    if not denominator:
        return "N/A"
    return f"{numerator / denominator:.1%}"


def main():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"Input file not found: {INPUT_FILE}")

    df = pd.read_csv(INPUT_FILE)
    required = {CASE_COL, ACTIVITY_COL}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns in the CSV: {sorted(missing)}")

    original_rows = len(df)
    df = df.dropna(subset=[CASE_COL, ACTIVITY_COL]).copy()
    df[CASE_COL] = df[CASE_COL].astype(str).str.strip()
    df[ACTIVITY_COL] = df[ACTIVITY_COL].astype(str).str.strip()
    df = df[(df[CASE_COL] != "") & (df[ACTIVITY_COL] != "")]

    sort_cols = [CASE_COL]
    for column in ("block_number", "log_index"):
        if column in df.columns:
            sort_cols.append(column)
    if len(sort_cols) == 1 and "timestamp" in df.columns:
        sort_cols.append("timestamp")
    df = df.sort_values(sort_cols, kind="stable")

    print(
        "Observed activities:",
        ", ".join(sorted(df[ACTIVITY_COL].unique())),
    )
    print(f"Decoded events: {len(df)}")
    if original_rows != len(df):
        print(f"Rows skipped (empty case/activity): {original_rows - len(df)}")

    order_df = build_order_cases(df)
    known_order_activities = set(order_df[ACTIVITY_COL])
    print(f"Transactions in extraction: {df[CASE_COL].nunique()}")
    print(f"Order events: {len(order_df)}")
    print(f"Distinct orders (orderId): {order_df['case_id'].nunique()}")
    excluded_events = len(df) - len(order_df)
    print(
        f"Events outside the order lifecycle (not evaluated here): "
        f"{excluded_events}"
    )

    quality = extraction_quality()
    pd.DataFrame([quality]).to_csv(
        QUALITY_FILE, index=False, encoding="utf-8-sig"
    )
    print("\n===== EXTRACTION QUALITY CHECK =====")
    if quality["status"] == "UNAVAILABLE":
        print(f"Measurement unavailable: {quality['reason']}")
    else:
        print(f"Status: {quality['status']}")
        print(
            "Raw logs: {raw_events} | decoded: {decoded_events} | "
            "matching identifiers: {matched_events}".format(**quality)
        )
        print(
            "Raw not decoded: {raw_not_decoded} | decoded without raw: "
            "{decoded_without_raw} | raw/decoded duplicates: "
            "{raw_duplicates}/{decoded_duplicates} | invalid identifiers: "
            "{invalid_identifiers}".format(**quality)
        )
        coverage = (
            f"{quality['coverage']:.1%}"
            if quality["coverage"] is not None
            else "N/A"
        )
        print(f"Decoded coverage against raw logs: {coverage}")
        print(
            "This comparison checks consistency between the two CSV files; "
            "it does not prove that the requested Ethereum block range is complete."
        )

    results = []
    for case_id, group in order_df.groupby("case_id", sort=False):
        activities = group[ACTIVITY_COL].tolist()
        case_results = []
        for constraint in CONSTRAINTS:
            status, reason = evaluate_constraint(
                activities, constraint, known_order_activities, event_rows=group
            )
            case_results.append((constraint, status, reason))

        applicable = sum(status != NON_APPLICABLE for _, status, _ in case_results)
        satisfied = sum(status == CONFORME for _, status, _ in case_results)
        case_rate = satisfied / applicable if applicable else None
        for constraint, status, reason in case_results:
            results.append({
                "case_id": case_id,
                "order_id": case_id,
                "constraint_id": constraint["id"],
                "constraint_type": constraint["type"],
                "description": constraint["description"],
                "status": status,
                "is_compliant": (
                    True if status == CONFORME
                    else False if status == NON_CONFORME
                    else ""
                ),
                "reason": reason,
                "case_compliance_rate": (
                    case_rate if case_rate is not None else ""
                ),
                "activities": " -> ".join(activities),
            })

    result_columns = [
        "case_id",
        "order_id",
        "constraint_id",
        "constraint_type",
        "description",
        "status",
        "is_compliant",
        "reason",
        "case_compliance_rate",
        "activities",
    ]
    result_df = pd.DataFrame(results, columns=result_columns)
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    result_df.to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")

    print("\n===== REFERENCE LOG CONFORMANCE RESULTS =====")
    if result_df.empty:
        print("No order cases to analyze.")

    summary_rows = []
    for constraint in CONSTRAINTS:
        group = result_df[result_df["constraint_id"] == constraint["id"]]
        applicable_count = int((group["status"] != NON_APPLICABLE).sum())
        compliant_count = int((group["status"] == CONFORME).sum())
        violation_count = int((group["status"] == NON_CONFORME).sum())
        summary_rows.append({
            "constraint": constraint["id"],
            "constraint_type": constraint["type"],
            "description": constraint["description"],
            "cases": len(group),
            "applicable": applicable_count,
            "not_applicable": len(group) - applicable_count,
            "compliant": compliant_count,
            "non_compliant": violation_count,
            "compliance_rate": (
                compliant_count / applicable_count if applicable_count else ""
            ),
        })
    summary_df = pd.DataFrame(summary_rows)

    active_count = int((result_df["status"] != NON_APPLICABLE).sum())
    compliant_count = int((result_df["status"] == CONFORME).sum())
    summary_df = pd.concat([
        summary_df,
        pd.DataFrame([{
            "constraint": "GLOBAL",
            "constraint_type": "",
            "description": "All constraints",
            "cases": len(result_df),
            "applicable": active_count,
            "not_applicable": len(result_df) - active_count,
            "compliant": compliant_count,
            "non_compliant": int((result_df["status"] == NON_CONFORME).sum()),
            "compliance_rate": (
                compliant_count / active_count if active_count else ""
            ),
        }]),
    ], ignore_index=True)
    summary_df.to_csv(SUMMARY_FILE, index=False, encoding="utf-8-sig")
    display_summary = summary_df.copy()
    display_summary["compliance_rate"] = display_summary[
        "compliance_rate"
    ].apply(lambda rate: f"{rate:.1%}" if rate != "" else "N/A")
    print(
        display_summary[
            [
                "constraint",
                "cases",
                "applicable",
                "compliant",
                "non_compliant",
                "not_applicable",
                "compliance_rate",
            ]
        ].to_string(index=False)
    )

    violations = result_df[result_df["status"] == NON_CONFORME]
    print("\n===== DETECTED VIOLATIONS =====")
    if violations.empty:
        print("No violations found in the reference log.")
    else:
        for _, row in violations.iterrows():
            print(
                f"- Order {row['order_id']} | {row['constraint_id']} | "
                f"Events: {row['activities']}"
            )
            print(f"  Problem: {row['reason']}")

    not_applicable = result_df[result_df["status"] == NON_APPLICABLE]
    if not not_applicable.empty:
        print(
            "\nNOT APPLICABLE means the target event is absent from this order "
            "or a required preceding event is outside the extracted range."
        )
        print("See the per-order CSV for the exact reason for each check.")

    print(
        "\nOverall compliance rate on applicable checks: "
        f"{_format_rate(compliant_count, active_count)} "
        f"({compliant_count}/{active_count})."
    )
    if active_count == 0:
        print(
            "No rules are applicable. Check CONSTRAINTS and the activity "
            "names before drawing any business conclusion."
        )
    print(
        "These event consistency checks are not a PM4Py process-model "
        "alignment fitness calculation."
    )
    print(f"\nPer-order results: {OUTPUT_FILE}")
    print(f"Constraint summary: {SUMMARY_FILE}")
    print(f"Extraction quality report: {QUALITY_FILE}")


if __name__ == "__main__":
    main()
