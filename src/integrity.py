"""Cross-dataset checks: a record is rejected when the data it depends on was."""

from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping
from decimal import Decimal

from src.fields import RuleError

Validator = Callable[[dict[str, str]], dict]


def require_parent(
    validator: Validator,
    field: str,
    accepted_ids: Collection[str],
    parent_name: str,
) -> Validator:
    """Wrap a validator so records pointing at a rejected parent are rejected too."""
    def check(row: dict[str, str]) -> dict:
        record = validator(row)

        if record[field] not in accepted_ids:
            raise RuleError(
                f"{field} {record[field]} is not an accepted {parent_name}",
                rule=f"{field} is not an accepted {parent_name}",
            )

        return record

    return check


def reject_repeats(validator: Validator, key_fields: tuple[str, ...]) -> Validator:
    """Wrap a validator to accept each key once. Use a new wrapper for each pass."""
    seen = set()

    def check(row: dict[str, str]) -> dict:
        record = validator(row)
        key = tuple(record[field] for field in key_fields)

        if key in seen:
            label = " ".join(f"{field} {record[field]}" for field in key_fields)
            raise RuleError(
                f"{label} appears more than once",
                rule=f"{' '.join(key_fields)} appears more than once",
            )

        seen.add(key)
        return record

    return check


def item_totals(item_records: Iterable[dict]) -> dict[str, Decimal]:
    """Sum quantity * unit_price per order."""
    totals = defaultdict(Decimal)

    for item in item_records:
        totals[item["order_id"]] += item["quantity"] * item["unit_price"]

    return dict(totals)


def require_matching_total(
    validator: Validator,
    totals: Mapping[str, Decimal],
) -> Validator:
    """Wrap the order validator so an order must equal the sum of its items."""
    def check(row: dict[str, str]) -> dict:
        order = validator(row)
        expected = totals.get(order["order_id"])

        if expected is None:
            raise ValueError("order has no accepted items")

        if order["total_amount"] != expected:
            raise RuleError(
                f"total_amount {order['total_amount']} does not match "
                f"item total {expected}",
                rule="total_amount does not match item total",
            )

        return order

    return check
