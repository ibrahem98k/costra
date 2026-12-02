# COSTRA test report

## Environment and reproducible commands

Verification ran on Windows on 2026-12-02 with Python 3.12.14, Django 5.2.19, SQLite, Chart.js 4.5.1 and local Microsoft Edge via Playwright. Run the following from an initialized directory in the project environment.

```powershell
.\.venv\Scripts\python.exe manage.py test -v 1
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py migrate --check
.\.venv\Scripts\python.exe -m pip check
```

The final Django suite passed 60 tests, including schema guards, authentication, currency rules, receipt and batch posting, reservation and completion, returns and payments, expenses, reports, imports, backup and seed reset. The release sweep checked all 36 top-level and tab routes in authenticated and anonymous states. Django reported no system issues, unapplied migrations or schema drift. The package check reported no broken requirements.

## Financial reference

| Check | Expected | Observed |
| --- | ---: | ---: |
| Produced and sellable units | 100 | 100 |
| Batch cost | 1,500,000 IQD | 1,500,000 IQD |
| Revenue on 60 units | 1,500,000 IQD | 1,500,000 IQD |
| Historical COGS | 900,000 IQD | 900,000 IQD |
| Gross profit | 600,000 IQD | 600,000 IQD |
| Operating expenses | 200,000 IQD | 200,000 IQD |
| Operating profit | 400,000 IQD | 400,000 IQD |
| Gross margin | 40.00% | 40.00% |
| Operating margin | 26.67% | 26.67% |
| Remaining stock | 40 units | 40 units |
| Remaining stock value | 600,000 IQD | 600,000 IQD |

The reference used posting services and was checked in the dashboard, Profit Analysis and numeric XLSX cells. PDF signature checks covered seven report types and the credit note. Poppler renders of Profit & Loss, invoice and credit note were visually reviewed. The Poppler installation emitted warnings about unused font names. A formula-like string reopened as a text cell.

## Browser and Windows checks

- An independent browser database passed the purchase, recipe, batch, manual sale, damaged return, payment, expense and dashboard flow. The chart contained the expected net revenue. The search keyboard shortcut and onboarding navigation/skip were exercised.
- A separate seeded database passed responsive checks at 1440×900, 1280×800 and 390×844. Desktop and mobile captures were inspected. Annual filtering, spreadsheet download and invoice print preview passed. Edge requests were restricted to the loopback origin and no external requests or browser script errors were observed.
- On Windows, `setup.bat --demo`, `backup.bat`, `stop.bat`, rejected reset and confirmed reset passed using an isolated database and an installed virtual environment. Managed startup and cooperative stop ran on a separate loopback port and created a daily backup. An isolated fixture tested database and media restore and automatic retention. Administrator setup tests used simulated password input. The script's automatic opening of the default browser was not included in the Windows smoke check.

## Defects found and corrected

- Separated the initial sales migration from the finished stock ledger migration to resolve a dependency cycle.
- Fixed a wrapping sign-out control and inconsistent summary alignment at the mobile viewport.
- Fixed expense category option labels that displayed generic model text.
- Validated filtered charts after browser layout had settled. Initial immediate resize measurements reported overflow during chart reflow.

## Limits of this verification

In a subsequent clean extraction, `setup.bat --demo` created a fresh Python 3.12 environment, downloaded its dependencies, migrated SQLite, accepted an interactive administrator password and seeded the demo. `start.bat` handed the ready loopback URL to a controlled browser handler and `stop.bat` shut down the process. Two independent SQLite connections competed for the same batch and exactly one reserved the stock. The interactive `restore.bat` check authenticated and restored 300 original orders and the administrator, with a pre-restore archive retained.

This is academic validation with simulated data. Edge was the browser under test, and the automatic handoff used a configured handler. The Windows default-browser association, other operating system installations, keyboard and screen-reader combinations, and an extended multi-process workload remain unverified. The operating scope is one local administrator. Automatic backup after startup requires an authenticated request on a later day.
