# COSTRA technical guide

COSTRA uses Python 3.12, Django 5.2 LTS and SQLite. Django provides forms, sessions, CSRF, migration tracking and password hashing. A local installation fits the single-administrator scope and lets the app run without an external database or cloud account.

## Project map

- `config/` holds Django settings and route registration. `.local/` contains the generated secret, database, media and backup archives. The launcher always binds to loopback.
- `apps/catalog/`, `apps/inventory/`, `apps/production/`, `apps/sales/`, and `apps/finance/` own their models, form validation and posting workflows.
- `apps/reports/` reads posted allocations, returns, dated expenses, losses and cash activity. It generates shared totals for both the dashboard and financial reports. ReportLab produces PDFs and openpyxl writes XLSX.
- `apps/core/` handles local account setup, search, activity, settings, import, backup and sample data. Protected Django routes use login-required middleware by default. Sign-in has a persistent, workspace-level temporary cooldown.
- `templates/` and `static/costra/` provide the interface. Chart.js and its license are bundled locally. Currency formatting uses integer amounts. Chart series convert to JavaScript numbers for display.
- `tests/` uses Django's temporary database for application tests and separate temporary files for backup and restart checks.

## Extending a workflow

Start with its form and model. Add new authoritative rules to the posting service, so browser submissions and management commands follow the same rules. A posting service uses an immediate SQLite transaction and writes source snapshots, movements and audit history together. Conditional updates enforce reservation and stock bounds. Database constraints protect individual rows.

Use migrations for persistent model changes and test with `python manage.py test`. Add a dated test when changing a calculation. Run checks on a fresh test database before updating the sample data. Avoid putting monetary aggregates in JavaScript or copying reporting formulas into templates.

When discussing COSTRA, distinguish a purchase from a stock issue, a reservation from a sale, a credit from a cash refund, and gross profit from operating profit. Show the source invoice and stock ledger alongside the corresponding profit report.
