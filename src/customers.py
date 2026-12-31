"""Check and load customers."""

from src.database import connect
from src.fields import require_fields


CUSTOMER_FIELDS = (
    "customer_id",
    "customer_name",
    "city",
)


def validate_customer(row: dict[str, str]) -> dict[str, str]:
    """Check required customer values and remove surrounding spaces."""
    return require_fields(row, CUSTOMER_FIELDS)


def load_customers(customers: list[dict[str, str]]) -> int:
    """Insert new customers in one transaction."""
    inserted_count = 0

    with connect() as connection:
        with connection.cursor() as cursor:
            # One batched round trip instead of one per row; rowcount sums all rows.
            cursor.executemany(
                """
                INSERT INTO public.customers (
                    customer_id,
                    customer_name,
                    city
                )
                VALUES (%s, %s, %s)
                ON CONFLICT (customer_id) DO NOTHING;
                """,
                [
                    (
                        customer["customer_id"],
                        customer["customer_name"],
                        customer["city"],
                    )
                    for customer in customers
                ],
            )

            inserted_count = cursor.rowcount

    return inserted_count