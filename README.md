# Retail Data Platform

[![Pipeline tests](https://github.com/Neupane-pradip/retail-data-platform/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Neupane-pradip/retail-data-platform/actions/workflows/tests.yml)

**Python, PostgreSQL, dbt, Docker, GitHub Actions**

- **Problem:** Raw retail data contains errors that break reporting.
- **Built:** Validated ingestion → PostgreSQL → dbt warehouse, with CI.
- **Proof:** 111k real order lines loaded in 35 s; 576 orders with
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
python -m src.main
python -m src.reconcile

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
python -m src.olist data/olist-source
$env:RAW_DATA_DIR = "data/olist"
python -m src.main
python -m src.reconcile
```

Start from an empty database (`docker compose down -v`) so sample rows
are not mixed in. Run `Remove-Item env:RAW_DATA_DIR` to go back to the sample data.
To keep the setting, put `RAW_DATA_DIR=data/olist` in `.env` instead.

### Results of the last full run

| | Read | Loaded | Rejected |
|---|---:|---:|---:|
| Customers | 99,441 | 99,441 | 0 |
| Products | 32,951 | 32,951 | 0 |
| Orders | 99,441 | 98,089 | 1,352 |
| Order items | 112,650 | 111,158 | 1,492 |

Rejected orders: 576 have payments that do not equal their items plus
freight, 775 have no items, and 1 has no payment. Rejected items belong
to rejected orders. Mapping rules and details: [docs/olist.md](docs/olist.md).

## Testing

Python tests cover validation, duplicate deliveries, stale updates,
rollback, and reconciliation. dbt tests check keys, relationships,
allowed statuses, and totals. On every push, GitHub Actions runs the
whole chain on a temporary PostgreSQL database and loads the sample
files twice to check that replays are safe.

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

## More documentation

- [Design details](docs/design.md): data model, ingestion rules, warehouse
  models, sample results, limitations, and later improvements
- [Olist mapping and full results](docs/olist.md)

## AI assistance

Parts of this project were developed with help from Claude, Anthropic's AI coding assistant:

- the Docker Compose setup and the local run instructions
- the architecture diagram
