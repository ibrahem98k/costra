# COSTRA project rules

- Read IMPLEMENTATION_PLAN.md before continuing. Work through gates in order and record commands and actual results.
- Build for a single local administrator in English, IQD, Asia/Baghdad, and offline operation. Bind to loopback. Keep secrets, databases, uploads, and backups local.
- Use Decimal for authoritative arithmetic and exact SQLite storage for balance mutations. Record business effective dates separately from timestamps.
- Use atomic, guarded posting services with inventory movements and historical snapshots. Keep posted source records immutable and correct them with allowed reversals or returns.
- Require manual selection of matching production batches for each sale allocation. Share financial queries across all reports and exports.
- Preserve unrelated work. Test in isolated databases and files. Use fictional demonstration data. Record deferred and unverified checks. Keep the app local.
