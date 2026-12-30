"""Field checks shared by the record validators."""

from decimal import Decimal, InvalidOperation

# The largest value NUMERIC(12, 2) can store.
MAX_MONEY = Decimal("9999999999.99")


def require_fields(row: dict[str, str], fields: tuple[str, ...]) -> dict[str, str]:
    """Return the required fields without surrounding spaces."""
    cleaned = {}

    for field in fields:
        value = row.get(field)

        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} is missing or empty")

        cleaned[field] = value.strip()

    return cleaned


def parse_money(value: str, field: str) -> Decimal:
    """Parse a non-negative amount in whole cents."""
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError(f"{field} must be a number") from None

    # Decimal also accepts "NaN" and "Infinity".
    if not amount.is_finite():
        raise ValueError(f"{field} must be finite")

    if amount < 0:
        raise ValueError(f"{field} must not be negative")

    if amount > MAX_MONEY:
        raise ValueError(f"{field} exceeds the supported maximum")

    if amount % Decimal("0.01") != 0:
        raise ValueError(f"{field} must represent whole cents")

    return amount
