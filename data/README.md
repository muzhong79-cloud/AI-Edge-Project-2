# Data snapshot

[City of San Diego Purchase Order Vendors](https://data.sandiego.gov/datasets/purchase-order-vendors/) is the source for `san_diego_2023_2025.csv.gz`. The snapshot was extracted on December 4, 2026 and includes **383,724 published source rows** dated in calendar years 2023–2025. Coverage is citywide across the published goods and services codes. Vendor address, name, and contact fields are omitted. Phone-like strings found in purchase descriptions were masked before publication. The retained vendor number is used to check whether repeated lines agree.

| Fields | Use |
|---|---|
| `PURCHASING_DOCUMENT`, `ITEM`, `DOCUMENT_DATE` | Identify and date order lines |
| `COMMODITY_CODE`, `COMMODITY_CODE_DESCRIPTION`, `SHORT_TEXT`, `DEPARTMENT` | Group purchases and identify comparable items |
| `ORDER_QUANTITY`, `ORDER_UNIT`, `NET_PRICE`, `EFFECTIVE_PRICE` | Estimate order quantities and compute weighted costs |
| `VENDOR_NUMBER` | Identify differences between repeated versions of a line |

[The aggregation code](../application/procurement_history.py) counts identical records of an order line once, puts shared department lines in an unallocated bucket, and excludes conflicting line versions. Annual order value uses the published `EFFECTIVE_PRICE`; weighted unit costs divide order value by ordered quantity within a matched department, commodity, item description, and unit. These records measure orders. They do not measure consumption, inventory, verified supplier quotes, or realized savings.

The Budget tab ([procurement_finance.py](../application/procurement_finance.py)) uses the same cleaned lines with three additions. It groups `DOCUMENT_DATE` into fiscal years (July–June), so FY2023 covers only January–June 2023 and FY2026 only July–December 2025. It maps `COMMODITY_CODE` (UNSPSC) to budget categories such as capital outlay and contracts & services. It uses `VENDOR_NUMBER` to measure dependence on single vendors and to tell recurring orders from one-time ones. The Order history tab shows the same categories by calendar year.

Snapshot SHA-256: `2fd5221606963b84a59c9ddc802825b70a7866905215b4dd0106ccaf3793f815`. Licensing details are on the source page.
