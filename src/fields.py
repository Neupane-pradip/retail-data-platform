"""Field checks shared by the record validators."""

from decimal import Decimal, InvalidOperation

# The largest value NUMERIC(12, 2) can store.
MAX_MONEY = Decimal("9999999999.99")


class RuleError(ValueError):
    """A failed check whose message contains values from the record.

    `rule` is the same text without those values, so rejections can be counted.
    """

    def __init__(self, message: str, rule: str):
        super().__init__(message)
        self.rule = rule


def require_fields(row: dict[str, str], fields: tuple[str, ...]) -> dict[str, str]:
    """Return the required fields without surrounding spaces."""
    # csv.DictReader puts values beyond the header under None. An unquoted comma,
    # as in 6,90, causes them and shifts the other values. Blank ones are harmless.
    if any(row.get(None, ())):
        raise ValueError("row has more values than the header")

    cleaned = {}

    for field in fields:
        value = row.get(field)

        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} is missing or empty")

        # PostgreSQL text cannot store this character.
        if "\0" in value:
            raise ValueError(f"{field} contains a NUL character")

        # Two stray quotes on different lines merge the rows between them.
        if "\n" in value or "\r" in value:
            raise ValueError(f"{field} contains a line break")

        cleaned[field] = value.strip()

    return cleaned


def parse_money(value: str, field: str) -> Decimal:
    """Parse a non-negative amount in whole cents."""
    # Decimal ignores underscores, so 6_90 would become 690.
    if "_" in value:
        raise ValueError(f"{field} must be a number")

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
