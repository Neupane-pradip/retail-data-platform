"""Run the whole pipeline: read, validate, save rejections and load.

Usage: python -m src.main
"""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

from src.customers import (
    CUSTOMER_FIELDS,
    load_customers,
    validate_customer,
)
from src.extract import read_csv
from src.integrity import (
    RepeatedRecordError,
    item_totals,
    reject_repeats,
    require_matching_total,
    require_parent,
)
from src.load import load_orders_and_items
from src.logging_config import configure_logging
from src.order_items import (
    ORDER_ITEM_FIELDS,
    validate_order_item,
)
from src.products import (
    PRODUCT_FIELDS,
    load_products,
    validate_product,
)
from src.reject import save_rejections, store_rejections
from src.validate import ORDER_FIELDS, validate_order


PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Loaded before RAW_DATA_DIR is read, so that .env can set it.
load_dotenv(PROJECT_ROOT / ".env")

# src/olist.py writes the default folder; RAW_DATA_DIR reads another one.
RAW_DIRECTORY = Path(os.environ.get("RAW_DATA_DIR", PROJECT_ROOT / "data" / "olist"))
REJECTED_DIRECTORY = PROJECT_ROOT / "data" / "rejected"
LOG_FILE = PROJECT_ROOT / "logs" / "pipeline.log"

logger = logging.getLogger("retail_pipeline")


def check_dataset(
    name: str,
    rows: list[dict[str, str]],
    validator,
    raw_record_key: str,
) -> list[dict]:
    """Validate one dataset, report its rejections and return the valid records."""
    rejection_path = REJECTED_DIRECTORY / f"{name}_rejected.json"
    valid_records = []
    rejected_records = []

    for record_number, row in enumerate(rows, start=1):
        try:
            record = validator(row)

        except ValueError as error:
            rejected_records.append(
                {
                    "record_number": record_number,
                    raw_record_key: row,
                    "reason": str(error),
                    "rule": getattr(error, "rule", str(error)),
                }
            )

            logger.warning(
                "Rejected %s record %s: %s",
                name,
                record_number,
                error,
            )

        else:
            valid_records.append(record)

    save_rejections(rejected_records, rejection_path)
    store_rejections(name, rejected_records, raw_record_key)

    logger.info("%s read: %s", name.capitalize(), len(rows))
    logger.info("Valid %s: %s", name, len(valid_records))
    logger.info("Rejected %s: %s", name, len(rejected_records))
    logger.info("Rejection report saved to %s", rejection_path)

    if not valid_records:
        raise ValueError(
            f"{name}.csv has no valid records; see {rejection_path}"
        )

    return valid_records


def log_load(
    changed_label: str,
    changed_count: int,
    skipped_label: str,
    valid_count: int,
) -> None:
    logger.info("%s: %s", changed_label, changed_count)
    logger.info("%s: %s", skipped_label, valid_count - changed_count)


def split_items(validator, rows: list[dict[str, str]]) -> tuple[list[dict], set[str]]:
    """Return the accepted items and the IDs of orders that lost a line.

    Rejections are reported later, when order_items itself is checked.
    """
    accepted = []
    incomplete_ids = set()

    for row in rows:
        try:
            accepted.append(validator(row))
        except RepeatedRecordError:
            pass  # an exact copy was accepted, so the order lost nothing
        except ValueError:
            incomplete_ids.add((row["order_id"] or "").strip())

    return accepted, incomplete_ids


def read_dataset(name: str, columns: tuple[str, ...]) -> list[dict[str, str]]:
    path = RAW_DIRECTORY / f"{name}.csv"
    logger.info("Reading %s from %s", name, path)
    return read_csv(path, columns)


def run_pipeline() -> None:
    """Load the four files, parents first.

    Orders need their customers, and items need their orders and products.
    """
    logger.info("Retail data pipeline started")

    # Read everything first, so a broken file stops the run before any load.
    customer_rows = read_dataset("customers", CUSTOMER_FIELDS)
    product_rows = read_dataset("products", PRODUCT_FIELDS)
    order_rows = read_dataset("orders", ORDER_FIELDS)
    item_rows = read_dataset("order_items", ORDER_ITEM_FIELDS)

    # shortcut: accepted IDs come from this run's files, so each file must be a
    # full snapshot; query the database for known IDs if loads become incremental.
    customers = check_dataset(
        "customers",
        customer_rows,
        reject_repeats(validate_customer, ("customer_id",)),
        raw_record_key="raw_customer",
    )
    log_load(
        "Customers inserted",
        load_customers(customers),
        "Existing customer IDs skipped",
        len(customers),
    )

    products = check_dataset(
        "products",
        product_rows,
        reject_repeats(validate_product, ("product_id",)),
        raw_record_key="raw_product",
    )
    log_load(
        "Products inserted",
        load_products(products),
        "Existing product IDs skipped",
        len(products),
    )

    product_ids = {product["product_id"] for product in products}

    def new_item_validator():
        """Build a validator for one pass over the items; it remembers seen lines."""
        return reject_repeats(
            require_parent(
                validate_order_item, "product_id", product_ids, "product"
            ),
            ("order_id", "line_number"),
        )

    # An order is accepted only if none of its items was rejected and its total
    # equals their sum. So the items are checked twice: here, and below to load them.
    accepted_items, incomplete_ids = split_items(new_item_validator(), item_rows)
    validate_full_order = require_matching_total(
        require_parent(
            validate_order,
            "customer_id",
            {customer["customer_id"] for customer in customers},
            "customer",
        ),
        item_totals(accepted_items),
        incomplete_ids,
    )

    orders = check_dataset(
        "orders",
        order_rows,
        # One file may hold several versions of an order, but each only once.
        reject_repeats(validate_full_order, ("order_id", "source_updated_at")),
        raw_record_key="raw_order",
    )

    items = check_dataset(
        "order_items",
        item_rows,
        require_parent(
            new_item_validator(),
            "order_id",
            {order["order_id"] for order in orders},
            "order",
        ),
        raw_record_key="raw_order_item",
    )

    changed_orders, inserted_items = load_orders_and_items(orders, items)
    log_load(
        "Orders inserted or updated",
        changed_orders,
        "Equal or older versions skipped",
        len(orders),
    )
    log_load(
        "Order items inserted",
        inserted_items,
        "Existing order lines skipped",
        len(items),
    )

    logger.info("Retail data pipeline finished successfully")


def main() -> None:
    configure_logging(LOG_FILE)

    try:
        run_pipeline()

    except Exception:
        logger.exception("Retail data pipeline failed")
        raise


if __name__ == "__main__":
    main()