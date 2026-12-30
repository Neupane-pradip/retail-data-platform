# Design details

Data model, ingestion rules, warehouse models, sample results and limitations.
For an overview, see the [README](../README.md).

## Where to start reading the code

Follow one order through the pipeline:

1. `src/main.py`: `run_pipeline` calls every step in order. Start here.
2. `src/extract.py`: reads a CSV file.
3. `src/validate.py`: checks one order. `src/customers.py`, `src/products.py`
   and `src/order_items.py` do the same for the other files, and
   `src/fields.py` holds the checks they share.
4. `src/integrity.py`: checks across files, such as order total against items.
5. `src/reject.py`: saves the rejected rows with their reasons.
6. `src/load.py`: writes orders. The other load functions are in the same
   files as their checks, and `src/database.py` opens the connection.
7. `src/reconcile.py`: compares the stored totals after loading.
8. `warehouse/models/`: staging, then marts.

`src/olist.py` runs before all of this. It converts the Olist download into
the four CSV files.

## Source data model

| Table | One row represents |
|---|---|
| customers | One customer |
| products | One product |
| orders | One order |
| order_items | One line within an order |

Foreign keys connect orders to customers and item lines to orders
and products.

The selling price is stored on each item line independently of the
product's current catalogue price.

## Ingestion features

- Required-field, date, status, quantity, and money validation.
- Python Decimal for monetary values.
- Timezone-aware source timestamps normalised to UTC.
- Rejected rows saved to JSON files and the `rejections` table, with original
  values and reasons.
- A file without any valid record stops the run with an error.
- Timestamped progress and error logs.
- One transaction per dataset load.
- Duplicate protection through primary keys.
- Newer-version updates for orders.
- Reconciliation of stored order and item totals.

### Existing-record policies

| Dataset | Policy |
|---|---|
| Customers | Skip existing IDs |
| Products | Skip existing IDs |
| Orders | Accept newer source versions |
| Order items | Replaced together with their order; otherwise kept |

Equal or older order versions are skipped. This prevents stale deliveries
from overwriting newer order information.

When a newer order version is accepted, its stored lines are deleted and the
lines from the same delivery are loaded. Lines of unchanged or skipped orders
are kept as they are.

A row repeated within one file is rejected after its first valid copy. For
orders, only the same order with the same update time is a repeat. This way a
repeated line is not counted twice in the order total.

## Analytics warehouse

dbt builds the following models in the analytics schema.

| Layer | Models | Purpose |
|---|---|---|
| Staging | stg_customers, stg_products, stg_orders, stg_order_items, stg_rejections | Consistent source representation |
| Dimensions | dim_customers, dim_products | Current descriptive attributes |
| Fact | fct_order_items | Quantities and selling values per order line |
| Reporting | rpt_product_sales | Completed sales grouped by product |
| Reporting | rpt_rejection_counts | Rejected rows counted per dataset and reason |

Staging models are views. Dimensions, the fact model, and the reports
are tables refreshed by dbt builds.

The warehouse uses business IDs as dimension keys and represents current
attributes and order status rather than historical versions.

## Sample data and results

All source records are synthetic.

| Dataset | Records |
|---|---:|
| Customers | 3 |
| Products | 5 |
| Source orders | 8 |
| Valid orders | 5 |
| Rejected orders | 3 |
| Order items | 10 |

The three rejected orders contain a negative amount, an invalid date,
and an unsupported status.

| Order-status total | Value |
|---|---:|
| Completed | 199.99 |
| Refunded | 74.90 |
| Cancelled | 35.50 |
| All statuses | 310.39 |

All five order totals match their item totals.

The product-sales report uses historical selling prices and includes
only orders currently marked completed. Its total reconciles to 199.99.

These values are order-status measures, not accounting revenue or
payment-event history.

## Current limitations

- Customer and product corrections are not applied. Item corrections need a
  newer version of their order.
- Equal order timestamps with conflicting values are skipped.
- Invalid database references fail the dataset load.
- Transactions are per dataset, not across the whole pipeline. If a run stops
  between orders and items, replaced orders have no lines until the same files
  are loaded again.
- Reconciliation detects inconsistencies after loading without undoing loads.
- Files are read into memory.
- Rejection reports are replaced each run, one dataset at a time. If a run
  stops halfway, the report mixes two runs until the next complete run.
- Source status and attribute history are not retained.
- Warehouse tables require a new dbt build after ingestion changes.
- Separate shipping fees, additional taxes, and order-level discounts
  are outside the sample model.
- This is a learning implementation rather than a production deployment.

## Later improvements

- Airflow scheduling and orchestration.
- Historical dimension tracking.
- More complete correction policies.
- Monitoring, log rotation, and run identifiers.
- Separate database roles with narrower permissions.
