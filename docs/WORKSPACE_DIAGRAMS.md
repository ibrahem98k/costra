# Workspace use cases and data flow

## Use cases

```mermaid
flowchart LR
  A[Administrator]
  subgraph C[COSTRA]
    U1([Authenticate and manage local account])
    U2([Maintain products and stock definitions])
    U3([Receive purchases and complete batches])
    U4([Reserve batch quantities and post orders])
    U5([Record returns, payments and expense adjustments])
    U6([Inspect stock, reports and print documents])
    U7([Import definitions and maintain backups])
  end
  A --- U1
  A --- U2
  A --- U3
  A --- U4
  A --- U5
  A --- U6
  A --- U7
```

## DFD level 0

```mermaid
flowchart LR
  A[Administrator] -->|Credentials, catalog and transactions, report filters| C((0 COSTRA))
  C -->|Validation, balances, profit and documents| A
```

## DFD level 1

```mermaid
flowchart LR
  A[Administrator]
  A -->|Credentials| P1((1 Authenticate))
  P1 <--> D1[(Users and sessions)]
  P1 -->|Local session| A
  A -->|Catalog, recipes and purchase inputs| P2((2 Maintain stock and production))
  P2 <--> D2[(Catalog, inventory and batch ledgers)]
  A -->|Orders, returns and cash entries| P3((3 Post sales and settlement))
  P3 <--> D2
  P3 <--> D3[(Sales, invoices, credits and payments)]
  A -->|Expense inputs| P4((4 Post expenses))
  P4 <--> D4[(Expenses and reversals)]
  A -->|Period and document filters| P5((5 Compute and export))
  D2 --> P5
  D3 --> P5
  D4 --> P5
  P5 -->|Period totals and documents| A
```
