# COSTRA implementation plan

Complete phases in sequence. Each gate depends on the preceding phase. Test operational flows on isolated data and update the requirements checklist with evidence.

| Phase | Work | Gate |
| --- | --- | --- |
| 01 | Requirements, architecture, Django bootstrap and local config | Imports and Django check |
| 02 | Models, constraints, exact amounts, units, dates, snapshots and service boundaries | Fresh migrations, constraint and arithmetic tests |
| 03 | Single administrator, login, account security and protected routes | Authentication and CSRF checks |
| 04 | Dark workspace, local assets and responsive components | Browser review and keyboard checks |
| 05 | Catalog, suppliers, receipts and inventory | Receipt valuation and ledger reconciliation |
| 06 | Recipes, batches, losses and pricing tools | Rollback, historical costs and defect cases |
| 07 | Orders, allocation, returns, cash movements and expenses | Reference sale, oversell and reversal tests |
| 08 | Dashboard, reports, product comparison, targets and scenarios | Reference totals, filters and loss periods |
| 09 | Reports, invoice and credit PDF/XLSX/print | Open exports and reconcile totals |
| 10 | Search, notifications, import, onboarding, settings and maintenance scripts | Feature tests and temporary restore |
| 11 | Deterministic rolling demo data and guarded reset | Idempotency, current month and stock reconciliation |
| 12 | Integration, accessibility, responsive and offline review | Full tests and documented browser evidence |
| 13 | Academic guides, diagrams and final handoff | Clean setup and verified documentation |

## Progress and decisions

- [x] Inspected the empty workspace. Git reported no repository. Preserved the existing work and outputs directories.
- [x] Defined scope, traceability, architecture and Django project structure.
- [x] Phase 01 gate passed. Installed the pinned environment, checked package compatibility, ran Django system checks and verified that repeated local initialization preserves the secret.
- [x] Started Phase 02. Implemented and migrated the catalog, raw inventory definitions and purchase records, and recipe/batch schema.
- [x] Added Decimal issue valuation and pricing, canonical units and inclusive-period helpers, with isolated tests.
- [x] Phase 02 gate passed. Added raw and finished movement ledgers, sales and finance schemas, business settings and invoice/credit snapshots. Documented the posting contracts, generated migrations and verified the schema on a fresh database.
- [x] Phase 03 gate passed. Added protected routes, administrator setup and reset, CSRF-protected sign-in and sign-out, password change, persistent sign-in cooldown and local error pages.
- [x] Phase 04 gate passed. Built the dark shell, local CSS/JS and SVG, persisted sidebar collapse, mobile keyboard menu, local password visibility, and dashboard backed by catalog/production queries.
- [x] Started Phase 05 with purchase posting and safe reversal. Both update the exact raw-material stock balance, append movements, and log activity inside one transaction.
- [x] Phase 05 gate passed. Added catalog and inventory views, categories/variants, protected validated images, supplier history, purchase draft/post/reverse, raw and finished stock reports, and persisted low-stock alerts.
- [x] Phase 06 gate passed. Added variant recipes, batch draft and review screens, historical material and recipe snapshots, atomic completion and safe voiding, batch history, non-posting cost estimator and smart pricing.
- [x] Started Phase 07. Implemented manual multi-batch reservation, release, cancellation and completion services, with proportional net revenue and historical cost allocation, exact remaining value, and invoice snapshots.
- [x] Phase 07 gate passed. Added order/customer forms, preserved prior allocations after release and edits, and implemented return/credit, payment/refund, and expense workflows.
- [x] Phase 08 gate passed. Added shared dated financial queries, dashboard metrics and local Chart.js trend, period presets and inclusive custom periods, product profitability and comparison, scenario calculators and current-month profit target.
- [x] Phase 09 gate passed. Added print previews and PDF/XLSX exports for seven reports, and original invoice and credit note print/PDF documents from snapshots.
- [x] Started Phase 10. Added a business profile and default variant threshold, global keyboard search, activity log, onboarding and persistent read controls for low-stock notices.
- [x] Phase 10 gate passed. Added atomic create-only CSV import, backup and authenticated restore, seven-day automatic backup retention, startup and request-time backup, Windows launchers, order/backup/target notices, protected logo upload and scenario defaults. Targets can be edited for any month.
- [x] Phase 11 gate passed. Seeded 12 rolling months through the posting services, including 300 orders, split allocations, payment and return activity, 50 batches and 60 expenses. Added an explicit, backed-up reset preserving the local account and profile.
- [x] Phase 12 critical-path gate passed. Verified automated checks, Windows smoke tests, rendered documents, seeded desktop/mobile views and browser journeys under loopback-only requests. The independent verification limits are in the test report.
- [x] Phase 13 handoff prepared. Updated README, supplied the walkthrough and academic guides, listed persisted models and constraints, and included Mermaid diagram source and verification evidence.

## Verification on 2026-12-02

- Windows, bundled Python 3.12.14, Django 5.2.19, SQLite. Package versions are pinned in requirements.txt.
- `scripts/init_local.py` created the local secret on the first run and preserved it on the second.
- `python -m pip check` found no broken requirements. `python manage.py check` found no issues.
- `python manage.py migrate --noinput` applied built-in and initial catalog, inventory and production migrations. `python manage.py makemigrations --check --dry-run` found no schema drift.
- `python manage.py test -v 1` passed 8 tests with a fresh temporary SQLite database. The numeric reference coverage is at the helper level. The complete purchase-to-sale workflow and report/export reconciliation await posting and reporting services.
- Phase 02 migration generation initially picked a circular sales/production dependency. Sales now depends on the original batch migration and the finished ledger depends on sales. Preserved the bootstrap database, which contained framework metadata only, in `.local` and ran `migrate --noinput` from scratch. Migration drift check passed and all 11 tests passed.
- Phase 03 applied `core.0002_loginthrottle`. `manage.py check` passed and `manage.py test -v 1` passed 19 tests, including anonymous access, request-forgery protection, cooldown expiry, password change, and create/reset behavior.
- Phase 04 Playwright ran against local Edge and an isolated SQLite database using `work/phase04_browser.cjs`. Passed keyboard menu/escape, persisted collapse, password visibility, real batch rows, empty state, viewport overflow and blocked off-loopback traffic. Inspected screenshots at 1440×900, 1280×800 and 390×844. Fixed the mobile sign-out wrap and summary alignment and added a table scroll cue. System fonts and local custom CSS are used. Chart.js and chart-specific checks will be added with reporting.
- Initial Phase 05 tests verify 150 g valued at 1,600,000 IQD from two receipts, rejection of double posting, transactional rollback on incompatible units, and a dated reversal with source history preserved.
- Phase 05 migration `inventory.0003_lowstockalert` applied. `manage.py test tests.test_catalog_inventory -v 1` passed 4 tests covering image re-encoding, anonymous access and removal, archival and duplicate variants, and purchase posting/reversal with alert resolution. Edge and Playwright verified a browser-created two-line receipt of 1,500 g valued at 16,000 IQD and two linked movement entries with off-loopback traffic blocked. The browser helper is `work/phase05_browser.cjs`.
- Phase 06 migrations added material costing categories, an optional link from raw garments to their exact variant, and the historical batch recipe snapshot. Five production tests passed. They verified 300,000 IQD total cost on 18 sellable units, all-defective loss and its reversal, atomic rollback, historical recipe retention, and calculators. Edge and Playwright verified a two-line purchase, catalog, variant, recipe and batch posting via `work/phase06_browser.cjs`. Browser fixture actual cost was 300,133.33 IQD, with 18 sellable units costing 16,674.07 IQD each and 1,300 g remaining. Off-loopback requests were blocked.
- Initial Phase 07 tests verified reserve/release/reconfirm/cancel, contention for the same stock, mixed-variant rejection with rollback, split-batch completion with 175,000 IQD revenue and 109,500 IQD COGS, frozen invoice values and exact residual cents. These services have no sales screens yet.
- At this checkpoint `manage.py test -v 1` passed all 36 tests. `manage.py makemigrations --check --dry-run` found no schema drift, and `manage.py migrate --check` found no pending migrations.
- Phase 07 applied `sales.0002` to preserve old allocation records when editing an order after releasing reservations. Settlement tests passed for exact partial-return cost and credit, stock restoration, immutable invoice value, duplicate and excess cash rejection, compensating cash entries and dated expense reversals.
- The Phase 08 financial reference through production completion, 60-unit order and expense posting produced 1,500,000 IQD revenue, 900,000 IQD COGS, 600,000 IQD gross profit, 400,000 IQD operating profit, 40.00% gross margin and 26.67% operating margin. Remaining stock was 40 units worth 600,000 IQD. Dashboard and Profit Analysis matched. Separate effective-date tests verified a damaged return and expense reversal. Chart.js 4.5.1 is bundled with its license.
- The Phase 07–08 Edge/Playwright journey created a purchase, recipe, batch, order, return, payment and expense through HTML forms and verified the dashboard and Chart.js data with off-loopback traffic blocked. The test is `work/phase08_browser.cjs`.
- Phase 09 export tests reopened the Profit & Loss workbook with numeric amounts matching the reference, tested spreadsheet formula string handling, authenticated access, PDFs for all seven report types and credit notes, print previews and the invoice’s original amount. Poppler renders of Profit & Loss, invoice and credit note were visually inspected. Poppler emitted font configuration warnings for unused font names, with readable rendered output.
- Phase 10 tested import confirmation and full-file rejection, archive path validation, media/database restoration and seven retained automatic snapshots alongside manual ones. `work/verify_managed_server.py` passed managed startup, automatic backup and polling for a cooperative local stop.
- Phases 11–12 verified deterministic seed counts and stock movement reconciliation in a temporary database, a repeat seed with no duplicate data, and a Windows setup/backup/stop/reset test in `work/verify_windows_launchers.py`. The workspace database now contains the fictional demo and awaits interactive administrator creation.
- The full suite passed 54 tests. Django checks found no issues or migration drift, and pip reported compatible dependencies. Seeded Edge/Playwright checks at 1440×900, 1280×800 and 390×844 passed date filtering, charts, an XLSX download and invoice preview with non-loopback requests blocked.
- The release audit added historical unit cost to batch selection, order totals and payment state, effective-date filtering with signed expense totals, and sales category and balance analysis. The expanded suite passed 60 tests. A clean Windows extraction passed fresh environment setup, interactive administrator creation, automatic URL handoff to a controlled browser handler, cooperative stop, authenticated restore and simultaneous reservation checks. The Edge walkthroughs passed again.

System Python resolved to a Windows Store alias and the Python launcher was absent. The bundled Python 3.12.14 runs and is the development fallback. The intended target remains Python 3.12.

Catalog picture follow-up added 11 local illustrations to the existing demo without reseeding. All 15 catalog thumbnails were confirmed in the live Products response, and each authenticated image endpoint returned a valid PNG. Fresh demo seeding now installs all 15 assets.

Presentation follow-up reorganized dashboard metrics and charts, clarified primary actions, refined navigation and enlarged catalog thumbnails. Edge/Playwright verified the seeded dashboard at 1440×900, 1280×800 and 390×844, decoded all 15 catalog pictures, and passed period filtering, workbook download and invoice preview with external traffic blocked. All 60 Django tests passed.

Workspace usability redesign grouped navigation and settings tools, added an overview beside the chart, made shared mobile lists display every field as labeled records, and reorganized forms and report links. All 60 Django tests and the Edge purchase-to-expense workflow passed. The seeded browser check also covered desktop and mobile layouts, all catalog pictures, settings links, period filtering, spreadsheet download and invoice preview with external requests blocked.

Use variant-specific recipes, line-level discounts and completed-order payments. Inventory valuation is current. SQLite uses immediate write transactions and guarded stock mutations. Store monetary totals exactly and use Decimal in computation. Use Django templates and maintainable local CSS with minimal JavaScript.

Replaced the fifteen demo illustrations with photorealistic generated PNGs in `demo_assets/`. Verified that all fifteen authenticated image endpoints served the corresponding local files without reseeding existing records.

Refined the product cards to prioritize images, price and availability while retaining the full table. Grouped longer trend periods for readability, made custom dates conditional, and placed order actions and totals beside the order lines. Batch status and quantity/cost summaries were made easier to scan. All 60 Django tests and seeded Edge desktop/mobile checks passed, including the complete purchase-to-sale and return workflow.

Added a separate Render Docker profile with a required persistent disk and one Gunicorn worker. Runtime initialization creates and preserves the signing key, migrates the database, creates the generated administrator once, and seeds the selected demo. The hosted test verified two initializations on the same database, sign-in, secure redirects, host validation, and retained product images and orders. All 61 Django tests passed. Docker and live Render deployment were not run from this Windows workspace.
