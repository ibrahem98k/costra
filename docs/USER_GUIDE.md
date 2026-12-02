# COSTRA user guide

Run `setup.bat --demo` to create the administrator and install the fictional dataset in an empty workspace. Run `start.bat` and sign in at [the loopback address](http://127.0.0.1:8000). The interface uses IQD and Asia/Baghdad business dates. Windows can continue offline after setup.

## Daily workflow

1. In **Products**, create the category, product and variants. Archive an item when it should be excluded from new transactions. Historical references remain intact.
2. In **Inventory**, create suppliers and materials with base units. A receipt can use a compatible purchase unit such as kilograms for a gram-based material. Review the purchase draft before posting it. See **Stock movements** for its trace.
3. In **Production & Costing**, add a recipe to the exact variant. Enter actual consumption, units produced, defects and separate direct charges. Complete the batch to post stock. Partial defects increase the cost of each sellable unit. An all-defective batch records a production loss. Completed batches can be reversed only when their source movements and unallocated output can be restored.
4. In **Sales & Orders**, create an order and add each line. Enter the final unit price and any line discount. On the allocation screen, pick a matching production batch and a quantity. Allocate additional batches from the order detail. Confirm to reserve the selected stock, or release reservations to revise the lines. Complete the order to recognize revenue, historical COGS and the invoice.
5. Record payments and refunds separately in the completed order. A return creates a credit note. Restockable units return to the selected batch. Damaged units produce an inventory loss. Complete any cash refund as a separate transaction.
6. Use **Expenses** for operating costs such as rent and marketing. Post drafts to recognize the cost. A reversal shows on its own date.
7. Use **Dashboard** and **Analytics & Reports** for inclusive periods and posted financial totals. Current stock remains a current balance when a historical period is selected. Use the print preview for PDF or XLSX downloads. The cost, pricing, break-even and what-if tools model scenarios.
8. In **Settings**, maintain the business profile and passwords, manage target amounts, preview and confirm CSV imports, inspect activity and run backups. Use **Search** or Ctrl+K to find documents and catalog records. Open **Notifications** to review low stock and events.

Start with the six-step workspace tour from the dashboard. Skip or finish it to hide the invitation. Replay it from Settings.

## Local maintenance

- Stop the managed server with Ctrl+C or `stop.bat`. Run `backup.bat` for a manual database and media snapshot.
- To restore, stop COSTRA and run `restore.bat BACKUP-FILENAME.zip`. Enter the current administrator password and type `RESTORE`. A separate archive preserves the current database and media before replacement.
- For a marked demo workspace, use `reset_demo.bat` and type `RESET DEMO` only when you intend to replace its current operational records. A backup is made first. The current account and business profile survive the reset.
