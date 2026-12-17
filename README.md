# Retail Data Platform

[![Pipeline tests](https://github.com/Neupane-pradip/retail-data-platform/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Neupane-pradip/retail-data-platform/actions/workflows/tests.yml)

**Python, PostgreSQL, dbt, Docker, GitHub Actions**

- **Problem:** Raw retail data contains errors that break reporting.
- **Built:** Validated ingestion → PostgreSQL → dbt warehouse, with CI.
- **Proof:** 109k real order lines loaded in 38 s; 576 orders with
  mismatched payments caught; 66 dbt tests pass.
  See [Run it on real data](#run-it-on-real-data-olist).

A data engineering learning project. It runs on a small sample dataset
and on the real [Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
e-commerce dataset (about 100k orders). It covers ingestion, relational
modelling, data quality, warehouse transformations, reporting, and
continuous integration.

![Animated architecture: CSV files are validated in Python, rejected rows go to JSON reports, valid rows load into PostgreSQL, totals are reconciled, and dbt builds and tests the warehouse; GitHub Actions runs the whole chain on every push](docs/architecture.svg)

## How it works

1. Read customers, products, orders, and order items from CSV.
2. Validate records and save rejection reasons to JSON reports and a
   `rejections` table.
3. Load valid records into PostgreSQL.
4. Check that order totals match their item totals.
5. Build staging views, dimensions, a fact table, a sales report, and a
   rejection-count report with dbt.
6. Test the data and reconcile reporting totals.

## Tools

Python, PostgreSQL, Docker Compose, Psycopg, python-dotenv,
unittest, dbt Core, Git, GitHub, and GitHub Actions.

## Run it locally

Requires Docker and Python 3.12 or newer. Commands are for PowerShell;
on macOS/Linux use `cp` and `source .venv/bin/activate`.

```powershell
# 1. Settings: copy the template and choose a password
Copy-Item .env.example .env

# 2. Start PostgreSQL (the first start creates the tables)
docker compose up -d --wait

# 3. Install the pipeline dependencies
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install "psycopg[binary]>=3,<4" "python-dotenv>=1,<2"

# 4. Load the sample data and check that totals match
python src/main.py
python src/reconcile.py

# 5. Run the tests (RUN_DB_TESTS=1 includes the database tests)
$env:RUN_DB_TESTS = "1"
Get-Content .env | ForEach-Object { if ($_ -match '^\s*([^#=]+)=(.*)$') { Set-Item "env:$($matches[1])" $matches[2] } }
python -m unittest discover -s tests
```

Build and test the dbt warehouse in a separate environment:

```powershell
python -m venv .venv-dbt
.\.venv-dbt\Scripts\python.exe -m pip install "dbt-core==1.12.6" "dbt-postgres==1.11.0"
Copy-Item warehouse/profiles.example.yml warehouse/profiles.yml
.\.venv-dbt\Scripts\dbt.exe build --project-dir warehouse --profiles-dir warehouse
```

dbt reads the connection from environment variables, so run the
`Get-Content .env` line above in the same terminal first.

`docker compose down` stops the database and keeps the data;
`docker compose down -v` also deletes it, for a fresh start.

## Run it on real data (Olist)

The sample CSVs are tiny. The pipeline also runs on the
[Olist Brazilian E-Commerce dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce):
about 100k real, anonymised marketplace orders from 2016–2018.
Data by Olist, licensed CC BY-NC-SA 4.0. It is not stored in this repository.

```powershell
# Download and unpack (about 45 MB)
Invoke-WebRequest https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce -OutFile data/olist-source.zip
Expand-Archive data/olist-source.zip -DestinationPath data/olist-source

# Convert to the pipeline's CSV format (writes data/olist/), then load
python src/olist.py data/olist-source
$env:RAW_DATA_DIR = "data/olist"
python src/main.py
python src/reconcile.py
```

Start from an empty database (`docker compose down -v`) so sample rows
are not mixed in. Run `Remove-Item env:RAW_DATA_DIR` to go back to the sample data.

How Olist maps onto the model:

- **Order total** is the sum of the customer's payments, which is
  independent of the items. An order whose payments do not equal its
  items is rejected at ingestion with both amounts in the report, so
  only consistent orders reach the warehouse.
- **Line price** is item price plus freight, because payments include
  shipping. Each Olist item row is one unit, so quantity is 1.
- **Status:** `delivered` → `completed` and `canceled` → `cancelled`.
  In-flight states such as `shipped` and `invoiced` are kept as they are.
- **Names:** Olist publishes no customer or product names, so the
  customer's stable ID and the product ID stand in for them.
  The product price is its latest sale price.
- **Amounts** are in Brazilian reais (BRL), although the dbt columns
  are named `_eur`.

Last full run:

| | Read | Loaded | Rejected | Main reason |
|---|---:|---:|---:|---|
| Customers | 99,441 | 99,441 | 0 | |
| Products | 32,951 | 32,341 | 610 | no category |
| Orders | 99,441 | 96,647 | 2,794 | see below |
| Order items | 112,650 | 109,492 | 3,158 | product or order was rejected |

Why the 2,794 orders were rejected:

- 576: payments do not equal the items plus freight
- 775: no items in the source
- 1: no payment
- 1,442: every item pointed to one of the 610 products rejected for
  having no category

Load time: about 40 s. The 66 dbt tests pass on the 109,492-row
fact table.

The same breakdown is in the warehouse as `analytics.rpt_rejection_counts`.
Values inside each reason, such as IDs and amounts, are replaced with `?`
so that rows group by rule:

| dataset | reason | rejected_count |
|---|---|---:|
| order_items | product_id ? is not an accepted product | 1,603 |
| order_items | order_id ? is not an accepted order | 1,555 |
| orders | order has no accepted items | 2,164 |
| orders | total_amount ? does not match item total ? | 629 |
| orders | total_amount is missing or empty | 1 |
| products | category is missing or empty | 610 |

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
- JSON rejection reports with original values and reasons.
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
| Order items | Skip existing order ID and line-number pairs |

Equal or older order versions are skipped. This prevents stale deliveries
from overwriting newer order information.

## Analytics warehouse

dbt builds the following models in the analytics schema.

| Layer | Models | Purpose |
|---|---|---|
| Staging | stg_customers, stg_products, stg_orders, stg_order_items | Consistent source representation |
| Dimensions | dim_customers, dim_products | Current descriptive attributes |
| Fact | fct_order_items | Quantities and selling values per order line |
| Reporting | rpt_product_sales | Completed sales grouped by product |

Staging models are views. Dimensions, the fact model, and the report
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
| Completed | €199.99 |
| Refunded | €74.90 |
| Cancelled | €35.50 |
| All statuses | €310.39 |

All five order totals match their item totals.

The product-sales report uses historical selling prices and includes
only orders currently marked completed. Its total reconciles to €199.99.

These values are order-status measures, not accounting revenue or
payment-event history.

## Testing and continuous integration

Python tests cover validation, duplicate deliveries, order corrections,
stale updates, foreign keys, historical selling prices, rollback,
and reconciliation outcomes.

dbt tests check required values, unique keys, relationships, allowed
statuses, fact totals, and reporting totals.

GitHub Actions is configured to:

- Create a temporary PostgreSQL database.
- Apply schema migrations.
- Run Python tests.
- Load and replay the sample files.
- Run ingestion reconciliation.
- Build and test the dbt warehouse.

## Project files

| Location | Purpose |
|---|---|
| src/ | Python ingestion and reconciliation |
| data/raw/ | Synthetic source files |
| sql/ | Schema migrations and SQL reports |
| tests/ | Python unit and integration tests |
| warehouse/models/ | dbt staging, warehouse, and reporting models |
| warehouse/tests/ | Custom SQL data tests |
| .github/workflows/tests.yml | Automated checks |
| docker-compose.yml | Local PostgreSQL with migrations applied on first start |
| .env.example | Connection settings template |
| warehouse/profiles.example.yml | dbt connection profile template |

## Current limitations

- Customer, product, and item corrections are not applied.
- Equal order timestamps with conflicting values are skipped.
- Invalid database references fail the dataset load.
- Transactions are per dataset, not across the whole pipeline.
- Reconciliation detects inconsistencies after loading without undoing loads.
- Files are read into memory.
- Rejection reports are replaced each run.
- Source status and attribute history are not retained.
- Warehouse tables require a new dbt build after ingestion changes.
- Separate shipping fees, additional taxes, and order-level discounts
  are outside the sample model.
- This is a learning implementation rather than a production deployment.

## Learning outcomes

Reliable batch ingestion, relational modelling, SQL joins and aggregation,
transactions, version-aware upserts, dimensional modelling, dbt,
automated testing, reconciliation, and continuous integration.

## Later improvements

- Airflow scheduling and orchestration.
- Historical dimension tracking.
- More complete correction policies.
- Monitoring, log rotation, and run identifiers.
- Separate database roles with narrower permissions.

## AI assistance

Parts of this project were developed with help from Claude, Anthropic's AI coding assistant:

- the Docker Compose setup and the local run instructions
- the architecture diagram
