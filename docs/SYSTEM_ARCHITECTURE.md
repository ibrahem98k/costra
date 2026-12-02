# Architecture sketch

Django views and forms handle HTTP and validation. Domain services post transactions through the ORM. Query functions return shared rows and totals for dashboard, reports and document generation. SQLite holds dated source records, immutable snapshots and stock movements.

- Catalog owns categories, products, variants and local product imagery.
- Inventory owns materials, units, suppliers, purchase lines and raw movements.
- Production owns variant recipes, batches, consumed-material snapshots and finished stock movements.
- Sales owns customers, order lines, batch allocations, payments, returns, and invoice snapshots.
- Finance owns operating expenses and targets. Reports reads posted entries. Core owns local workspace settings, authentication, onboarding and audit.

Each category has products, each product has variants, and each variant has recipes and batches. Purchases, recipes and batches reference materials. Order lines have allocations, each tied to its selected batch. Return lines point to the original allocation. Payment and refund records belong to orders.

Use atomic posting with conditional writes and database constraints. Persist exact extended monetary totals as integer minor units where needed for SQLite integrity and expose Decimal amounts in domain calculations. Move residual value on the final issue, allocation or return. Use the business effective date for period reporting.

## Workspace layout

Use a collapsible sidebar and sticky header, with Dashboard, Products, Inventory, Production & Costing, Sales & Orders, Expenses, Analytics & Reports, and Settings. Keep the requested dark palette and prioritize dense tables and forms. At mobile widths use off-canvas navigation and scroll wide tables within their containers.
