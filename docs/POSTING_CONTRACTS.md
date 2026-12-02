# Posting service contracts

Services accept a draft identifier or a request identifier, the effective business date, and the administrator. They validate dependencies and chronology inside an immediate SQLite transaction. Expected business rule violations surface as validation errors. Creation keys and status guards protect retries. Services return the posted record and record its activity in the same transaction.

| Owner | Operations | Atomic changes |
| --- | --- | --- |
| Inventory | Post or void a receipt | Update material quantity and value, snapshot input costs, write movements and linked reversals |
| Production | Complete or void a batch | Issue raw stock, snapshot actual inputs, record sellable stock or a full-defect loss, and reverse safe movements |
| Sales | Confirm, release, cancel or complete an order | Validate manually selected matching batches, update reservations and stock, and capture the allocation costs and invoice |
| Sales | Post a return, payment or refund | Enforce remaining return quantities or cash bounds, restore eligible stock, save the credit note and preserve the original sale |
| Finance | Post or reverse an expense | Freeze the source amount and record any reversal on its own effective date |

Reports read the dated source snapshots. Damaged return loss comes from the original cost on a damaged return line. Expense and production-loss reversals carry their own effective dates. Payments and refunds affect balances and cash only.
