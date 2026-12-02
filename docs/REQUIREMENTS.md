# COSTRA requirements

**Design and Implementation of a Cost and Profit Analysis System for Customized Apparel Businesses**

Small customized apparel businesses need to know which historical production costs became cost of goods sold and how those costs affect profit. COSTRA traces purchases through material consumption, production batches, manual sale allocations and returns.

One Administrator runs the system locally on Windows. Use English, IQD, Baghdad business dates and fictional Urban Thread Apparel demonstration data. Hosting, external integrations, advanced accounting, public registration and machine learning are outside scope.

## Traceability checklist

The table maps requirements to automated tests and browser evidence. The reference order was posted through the production and sales services and reconciled against the period totals, dashboard and workbook. See the [test report](TEST_REPORT.md) for the verification environment and its limits.

| ID | Requirement and principal inputs/outputs | Verification |
| --- | --- | --- |
| R01 | Manage products, variants, local images and recipes | CRUD, archive and upload tests in 05–06 |
| R02 | Convert material units, record supplier receipts and value raw stock at moving average | Conversion, purchase posting, reversal and residual reconciliation in 02 and 05 |
| R03 | Capture actual batch inputs and direct costs, sellable stock and full-defect loss | Snapshot, rollback and defective quantity tests in 06 |
| R04 | Reserve and post orders using manual batch allocation, plus customer history | Reservation state, multi-batch COGS and contention checks in 07 |
| R05 | Credit and restock returns, record damage losses and log separate cash movements | Partial and damaged return examples, dated credit and refund checks in 07 |
| R06 | Capture operating expenses and dated reversal entries | Reference calculation and period-boundary tests in 07–08 |
| R07 | Filter financial figures by date, rank and compare products, track monthly targets | Shared P&L, loss, empty period and comparison tests in 08 |
| R08 | Offer batch cost, gross-margin pricing, break-even and what-if calculators | Numeric oracles and no operational mutations in 02, 06 and 08 |
| R09 | Export reports, invoices and credit notes | PDF/XLSX/print fidelity and authorization checks in 09 |
| R10 | Provide search, notifications, CSV import and onboarding | Search links, deduplication, atomic import and replay tests in 10 |
| R11 | Manage business profile, audit, local backups/restore and guarded reset | Restore integrity, retention, protected reset and seed idempotency in 10–11 |
| R12 | Protect the single-admin workspace and provide an accessible offline interface | Auth/CSRF/upload checks, keyboard and viewport review, blocked external traffic in 03–04 and 12 |

## Financial reference oracle

For 100 units produced at 1,500,000 IQD, sell 60 at 25,000 IQD and record 200,000 IQD of operating expenses. Expected unit cost is 15,000, net sales 1,500,000, COGS 900,000, gross profit 600,000, operating profit 400,000 and remaining stock 40 units worth 600,000 IQD. Gross and operating margins are 40% and 26.67%. Verify the same numbers through posting, report queries, the dashboard and exports.
