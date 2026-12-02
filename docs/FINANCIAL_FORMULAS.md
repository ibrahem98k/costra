# Financial and stock rules

COSTRA stores posted IQD amounts in one-hundredths of a dinar and material balances in millionths of a canonical unit. Python Decimal handles contextual division and deterministic half-up rounding. Pieces require whole quantities. Ledger entries carry effective dates. Timestamps record when the operator posted the transaction.

- A posted receipt adds its invoiced material cost to the current stock value. The resulting moving-average rate is total remaining value divided by remaining quantity. Issues consume a proportion of the remaining value. The final full issue consumes the full residual value.
- Batch cost combines issued materials and separate external printing, external packaging, labor and other direct charges. Completed stock carries the full historical cost and the sellable units. An all-defective batch records a dated production loss.
- An order reserves its explicitly chosen batches before completion. A completed order uses the cost recorded for each chosen batch's actual stock. Each allocation receives its portion of the line price net of discounts. Deterministic residual rounding exhausts cost and revenue exactly. Signed cost components remain reconciled to COGS.
- Returns use the original allocation values. A restock returns the original value and units to the relevant batch. A damaged return reverses sale revenue and COGS and recognizes the original cost as a damaged return loss. A refund changes cash independently.
- Gross profit equals net revenue less COGS. Operating profit also deducts net operating expenses, batch losses and damaged return losses. Margin is shown only when net revenue is positive. Inventory valuation is current. Product profitability reports gross profit at product level because operating expenses belong to the whole business.

Contribution per unit is the scenario price less the variable cost per unit. A positive contribution gives a break-even threshold of ceiling(fixed expenses ÷ contribution). For 500,000 IQD fixed expenses with a 25,000 IQD price and 15,000 IQD variable cost, the threshold is 50 units and 1,250,000 IQD in revenue. What-if results are arithmetic on stated inputs and remain separate from posted figures. The academic demonstration uses deterministic arithmetic so each result can be reproduced from the source records.

## Verified reference

A 100-unit batch costing 1,500,000 IQD has a historical unit cost of 15,000 IQD. Selling 60 units at 25,000 IQD produces 1,500,000 IQD revenue, 900,000 IQD COGS and 600,000 IQD gross profit. An operating expense of 200,000 IQD yields 400,000 IQD operating profit. The remaining 40 units retain 600,000 IQD in inventory. Gross margin is 40.00% and operating margin is 26.67%. The automated reference exercises actual posting and checks the dashboard, Profit Analysis and XLSX output.
