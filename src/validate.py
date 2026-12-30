"""Step 2: check one order. Other files have their own checks; see fields.py."""

from datetime import date, datetime, timezone

from src.fields import parse_money, require_fields


# Final states, plus the in-flight states real (Olist) orders pass through.
ALLOWED_STATUSES = {
    "completed", "cancelled", "refunded",
    "created", "approved", "processing", "invoiced", "shipped", "unavailable",
}


def validate_order(row: dict[str, str]) -> dict:
    """Validate one raw order and return its typed values."""
    required_fields = (
        "order_id",
        "customer_id",
        "order_date",
        "total_amount",
        "status",
        "source_updated_at",
    )

    cleaned = require_fields(row, required_fields)

    try:
        order_date = date.fromisoformat(cleaned["order_date"])
    except ValueError:
        raise ValueError(
            "order_date must be a valid YYYY-MM-DD date"
        ) from None

    # Python also accepts forms such as 20261001, so compare with the original.
    if order_date.isoformat() != cleaned["order_date"]:
        raise ValueError("order_date must use YYYY-MM-DD format")

    amount = parse_money(cleaned["total_amount"], "total_amount")

    status = cleaned["status"].lower()

    if status not in ALLOWED_STATUSES:
        raise ValueError(
            "status must be one of: " + ", ".join(sorted(ALLOWED_STATUSES))
        )

    timestamp_text = cleaned["source_updated_at"]

    if "T" not in timestamp_text:
        raise ValueError(
            "source_updated_at must contain a date and time separated by T"
        )

    try:
        source_updated_at = datetime.fromisoformat(timestamp_text)
    except ValueError:
        raise ValueError(
            "source_updated_at must be a valid ISO timestamp"
        ) from None

    if (
        source_updated_at.tzinfo is None
        or source_updated_at.utcoffset() is None
    ):
        raise ValueError(
            "source_updated_at must include a timezone offset"
        )

    try:
        source_updated_at = source_updated_at.astimezone(timezone.utc)
    except OverflowError:
        raise ValueError(
            "source_updated_at is outside the supported date range"
        ) from None

    return {
        "order_id": cleaned["order_id"],
        "customer_id": cleaned["customer_id"],
        "order_date": order_date,
        "total_amount": amount,
        "status": status,
        "source_updated_at": source_updated_at,
    }