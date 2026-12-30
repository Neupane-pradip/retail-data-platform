"""Run the whole pipeline: read, validate, save rejections and load.

Usage: python -m src.main
"""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

from src.customers import (
    load_customers,
    validate_customer,
)
from src.extract import read_csv
from src.integrity import (
    item_totals,
    reject_repeats,
    require_matching_total,
    require_parent,
)
from src.load import load_orders
from src.logging_config import configure_logging
from src.order_items import (
    load_order_items,
    validate_order_item,
)
from src.products import (
    load_products,
    validate_product,
)
from src.reject import save_rejections, store_rejections
from src.validate import validate_order


PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Loaded before RAW_DATA_DIR is read, so that .env can set it.
load_dotenv(PROJECT_ROOT / ".env")

# RAW_DATA_DIR switches input, e.g. to data/olist; the default is the sample data.
RAW_DIRECTORY = Path(os.environ.get("RAW_DATA_DIR", PROJECT_ROOT / "data" / "raw"))
REJECTED_DIRECTORY = PROJECT_ROOT / "data" / "rejected"
LOG_FILE = PROJECT_ROOT / "logs" / "pipeline.log"

logger = logging.getLogger("retail_pipeline")


def process_dataset(
    name,
    filename,
    validator,
    loader,
    changed_label,
    skipped_label,
    raw_record_key: str,
) -> list[dict]:
    """Read, validate, report rejections, and load one dataset."""
    input_path = RAW_DIRECTORY / filename
    rejection_path = REJECTED_DIRECTORY / f"{name}_rejected.json"

    logger.info("Reading %s from %s", name, input_path)

    rows = read_csv(input_path)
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
            f"{filename} has no valid records; see {rejection_path}"
        )

    changed_count = loader(valid_records)
    skipped_count = len(valid_records) - changed_count

    logger.info("%s: %s", changed_label, changed_count)
    logger.info("%s: %s", skipped_label, skipped_count)

    return valid_records


def accepted_records(validator, rows: list[dict[str, str]]) -> list[dict]:
    """Return the records that pass the validator, silently skipping the rest."""
    accepted = []

    for row in rows:
        try:
            accepted.append(validator(row))
        except ValueError:
            pass  # reported later, when order_items itself is processed

    return accepted


def run_pipeline() -> None:
    """Load the four files, parents first.

    Orders need their customers, and items need their orders and products.
    """
    logger.info("Retail data pipeline started")

    # shortcut: accepted IDs come from this run's files, so each file must be a
    # full snapshot; query the database for known IDs if loads become incremental.
    customers = process_dataset(
        name="customers",
        filename="customers.csv",
        validator=reject_repeats(validate_customer, ("customer_id",)),
        loader=load_customers,
        changed_label="Customers inserted",
        skipped_label="Existing customer IDs skipped",
        raw_record_key="raw_customer",
    )

    products = process_dataset(
        name="products",
        filename="products.csv",
        validator=reject_repeats(validate_product, ("product_id",)),
        loader=load_products,
        changed_label="Products inserted",
        skipped_label="Existing product IDs skipped",
        raw_record_key="raw_product",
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

    # An order is accepted only if its total equals the sum of its accepted items.
    # So the items file is read twice: here for totals, and below to load it.
    totals = item_totals(
        accepted_records(
            new_item_validator(),
            read_csv(RAW_DIRECTORY / "order_items.csv"),
        )
    )
    validate_full_order = require_matching_total(
        require_parent(
            validate_order,
            "customer_id",
            {customer["customer_id"] for customer in customers},
            "customer",
        ),
        totals,
    )

    orders = process_dataset(
        name="orders",
        filename="orders.csv",
        # One file may hold several versions of an order, but each only once.
        validator=reject_repeats(
            validate_full_order, ("order_id", "source_updated_at")
        ),
        loader=load_orders,
        changed_label="Orders inserted or updated",
        skipped_label="Equal or older versions skipped",
        raw_record_key="raw_order",
    )

    process_dataset(
        name="order_items",
        filename="order_items.csv",
        validator=require_parent(
            new_item_validator(),
            "order_id",
            {order["order_id"] for order in orders},
            "order",
        ),
        loader=load_order_items,
        changed_label="Order items inserted",
        skipped_label="Existing order lines skipped",
        raw_record_key="raw_order_item",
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