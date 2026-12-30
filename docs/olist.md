# Olist: mapping and full results

How the pipeline maps the Olist dataset, and what the last full run loaded
and rejected. To run it yourself, see the [README](../README.md#run-it-on-real-data-olist).

## How Olist maps onto the model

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
- **Category:** a product without one gets `unknown`.
- **Amounts** are in Brazilian reais (BRL).

## Last full run

| | Read | Loaded | Rejected | Main reason |
|---|---:|---:|---:|---|
| Customers | 99,441 | 99,441 | 0 | |
| Products | 32,951 | 32,951 | 0 | |
| Orders | 99,441 | 98,089 | 1,352 | see below |
| Order items | 112,650 | 111,158 | 1,492 | order was rejected |

Why the 1,352 orders were rejected:

- 576: payments do not equal the items plus freight
- 775: no items in the source
- 1: no payment

610 products have no category in the source. They are loaded with the
category `unknown`, which keeps the 1,442 orders that contain them.

Load time: about 45 s for a first load on my computer. The 66 dbt tests pass on the 111,158-row
fact table.

The same breakdown is in the warehouse as `analytics.rpt_rejection_counts`.
Values inside each reason, such as IDs and amounts, are replaced with `?`
so that rows group by rule:

| dataset | reason | rejected_count |
|---|---|---:|
| order_items | order_id ? is not an accepted order | 1,492 |
| orders | order has no accepted items | 775 |
| orders | total_amount ? does not match item total ? | 576 |
| orders | total_amount is missing or empty | 1 |
