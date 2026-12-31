# Design details

Data model, ingestion rules, warehouse models and limitations.
Results are in [olist.md](olist.md).
For an overview, see the [README](../README.md).

## Where to start reading the code

Follow one order through the pipeline:

1. `src/main.py`: `run_pipeline` calls every step in order. Start here.
2. `src/extract.py`: reads a CSV file and checks its column names.
3. `src/validate.py`: checks one order. `src/customers.py`, `src/products.py`
   and `src/order_items.py` do the same for the other files, and
   `src/fields.py` holds the checks they share.
4. `src/integrity.py`: checks across files, such as order total against items.
5. `src/reject.py`: saves the rejected rows with their reasons.
6. `src/load.py`: writes orders together with their items. The other load
   functions are in the same files as their checks, and `src/database.py`
   opens the connection.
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
- One transaction for customers, one for products, and one for orders with
  their items.
- All four files are read and their headers checked before anything is loaded.
  An unclosed quote also stops the run there.
- Overlapping runs wait for each other when they load orders.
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

An order is rejected when any of its item rows is rejected, so it never loads
with a line missing. Exact copies of a line do not count.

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

The product-sales report uses historical selling prices and includes
only orders currently marked completed.

These values are order-status measures, not accounting revenue or
payment-event history.

## Current limitations

- Customer and product corrections are not applied. Item corrections need a
  newer version of their order.
- Equal order timestamps with conflicting values are skipped.
- Invalid database references fail the dataset load.
- There is no single transaction for the whole pipeline. If a run stops halfway,
  new customers and products can be stored without their orders.
- Reconciliation detects inconsistencies after loading without undoing loads.
- Two stray quotes on different lines merge the rows between them. The merged
  row is rejected and reported once, but the rows inside it are lost.
- Files are read into memory.
- Rejection reports are replaced each run, one dataset at a time. If a run
  stops halfway, the report mixes two runs until the next complete run.
- Source status and attribute history are not retained.
- Warehouse tables require a new dbt build after ingestion changes.
- Separate shipping fees, additional taxes, and order-level discounts
  are not modelled.
- This is a learning project, not a production deployment.

## Later improvements

- Airflow scheduling and orchestration.
- Historical dimension tracking.
- More complete correction policies.
- Monitoring, log rotation, and run identifiers.
- Separate database roles with narrower permissions.
