"""Check and load products."""

from src.database import connect
from src.fields import parse_money, require_fields


def validate_product(row: dict[str, str]) -> dict:
    """Validate a product and convert its price to Decimal."""
    required_fields = (
        "product_id",
        "product_name",
        "category",
        "current_price",
    )

    cleaned = require_fields(row, required_fields)

    return {
        "product_id": cleaned["product_id"],
        "product_name": cleaned["product_name"],
        "category": cleaned["category"],
        "current_price": parse_money(cleaned["current_price"], "current_price"),
    }


def load_products(products: list[dict]) -> int:
    """Insert new products in one transaction."""
    inserted_count = 0

    with connect() as connection:
        with connection.cursor() as cursor:
            # One batched round trip instead of one per row; rowcount sums all rows.
            cursor.executemany(
                """
                INSERT INTO public.products (
                    product_id,
                    product_name,
                    category,
                    current_price
                )
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (product_id) DO NOTHING;
                """,
                [
                    (
                        product["product_id"],
                        product["product_name"],
                        product["category"],
                        product["current_price"],
                    )
                    for product in products
                ],
            )

            inserted_count = cursor.rowcount

    return inserted_count