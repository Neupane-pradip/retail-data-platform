"""Convert the Olist Brazilian E-Commerce dataset into the pipeline's CSV format.

Usage: python -m src.olist <folder with the Olist CSVs> [output folder]

Values are mapped, not cleaned: bad source values stay bad, so the
pipeline's validators reject them with a reason. One exception: a product
without a category gets "unknown", so its orders are not lost with it.
"""

import csv
import sys
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from src.extract import read_csv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "olist"

# Olist timestamps are local São Paulo time without an offset.
OLIST_TIMEZONE = ZoneInfo("America/Sao_Paulo")

UNKNOWN_CATEGORY = "unknown"

STATUS_MAP = {"delivered": "completed", "canceled": "cancelled"}

# Olist has no "updated at" column, so the latest of these events is used.
UPDATE_TIMESTAMPS = (
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
)


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def money_sum(values: list[str]) -> str:
    """Sum money strings; an empty or unreadable value yields '' (rejected later)."""
    try:
        return str(sum((Decimal(value) for value in values), Decimal("0")))
    except InvalidOperation:
        return ""


def to_local_iso(timestamp: str) -> str:
    """'2017-10-02 10:56:33' -> '2017-10-02T10:56:33-03:00'; unreadable -> ''."""
    try:
        local = datetime.fromisoformat(timestamp).replace(tzinfo=OLIST_TIMEZONE)
    except ValueError:
        return ""

    return local.isoformat(timespec="seconds")


def convert_customers(rows: list[dict[str, str]]) -> list[dict]:
    # Olist is anonymised: there are no names, so the stable person ID stands in.
    return [
        {
            "customer_id": row["customer_id"],
            "customer_name": row["customer_unique_id"],
            "city": row["customer_city"],
        }
        for row in rows
    ]


def convert_products(
    rows: list[dict[str, str]],
    items: list[dict[str, str]],
    translations: dict[str, str],
) -> list[dict]:
    # Olist has no catalogue price: use the price of the product's latest sale.
    latest_sale = {}
    for item in sorted(items, key=lambda item: item["shipping_limit_date"]):
        latest_sale[item["product_id"]] = item["price"]

    return [
        {
            "product_id": row["product_id"],
            "product_name": row["product_id"],  # Olist publishes no product names
            "category": translations.get(
                row["product_category_name"], row["product_category_name"]
            ).strip()
            or UNKNOWN_CATEGORY,
            "current_price": latest_sale.get(row["product_id"], ""),
        }
        for row in rows
    ]


def convert_orders(
    rows: list[dict[str, str]], payments: list[dict[str, str]]
) -> list[dict]:
    paid = defaultdict(list)
    for payment in payments:
        paid[payment["order_id"]].append(payment["payment_value"])

    converted = []
    for row in rows:
        timestamps = [row[field] for field in UPDATE_TIMESTAMPS if row[field]]
        status = row["order_status"]
        payment_values = paid.get(row["order_id"])
        converted.append(
            {
                "order_id": row["order_id"],
                "customer_id": row["customer_id"],
                "order_date": row["order_purchase_timestamp"][:10],
                # Payments are independent of items, so reconciliation means something.
                "total_amount": money_sum(payment_values) if payment_values else "",
                "status": STATUS_MAP.get(status, status),
                "source_updated_at": to_local_iso(max(timestamps)) if timestamps else "",
            }
        )

    return converted


def convert_order_items(rows: list[dict[str, str]]) -> list[dict]:
    # One Olist row is one unit; payments include freight, so the line price does too.
    return [
        {
            "order_id": row["order_id"],
            "line_number": row["order_item_id"],
            "product_id": row["product_id"],
            "quantity": "1",
            "unit_price": money_sum([row["price"], row["freight_value"]]),
        }
        for row in rows
    ]


def convert(source: Path, output: Path) -> None:
    """Read the Olist files and write the four CSVs the pipeline expects."""
    items = read_csv(source / "olist_order_items_dataset.csv")
    translations = {
        row["product_category_name"]: row["product_category_name_english"]
        for row in read_csv(source / "product_category_name_translation.csv")
    }

    output.mkdir(parents=True, exist_ok=True)

    write_csv(
        output / "customers.csv",
        ["customer_id", "customer_name", "city"],
        convert_customers(read_csv(source / "olist_customers_dataset.csv")),
    )
    write_csv(
        output / "products.csv",
        ["product_id", "product_name", "category", "current_price"],
        convert_products(
            read_csv(source / "olist_products_dataset.csv"), items, translations
        ),
    )
    write_csv(
        output / "orders.csv",
        ["order_id", "customer_id", "order_date", "total_amount", "status", "source_updated_at"],
        convert_orders(
            read_csv(source / "olist_orders_dataset.csv"),
            read_csv(source / "olist_order_payments_dataset.csv"),
        ),
    )
    write_csv(
        output / "order_items.csv",
        ["order_id", "line_number", "product_id", "quantity", "unit_price"],
        convert_order_items(items),
    )


def main() -> None:
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)

    output = Path(sys.argv[2]) if len(sys.argv) == 3 else DEFAULT_OUTPUT
    convert(Path(sys.argv[1]), output)
    print(f"Olist data written to {output}")


if __name__ == "__main__":
    main()
