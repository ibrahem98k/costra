# COSTRA

**Design and Implementation of a Cost and Profit Analysis System for Customized Apparel Businesses**

COSTRA manages batch costing, inventory and profit analysis for a single customized apparel business. The current checkpoint includes order, return, payment and expense entry, period reporting, print/PDF invoices and credit notes, and PDF/XLSX financial reports.

## Verify the foundation on Windows

Install Python 3.12 and run these commands in the project directory. The dependency installation requires access to PyPI. The local runtime is designed for offline use once dependencies and assets are installed.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/init_local.py
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py test
```

The initializer stores the secret in `.local` and preserves an existing key. The database and uploaded files also live there.

Create the administrator and start the local server.

```powershell
.\.venv\Scripts\python.exe manage.py setup_admin
.\.venv\Scripts\python.exe manage.py start_costra
```

Open http://127.0.0.1:8000 and sign in using the password you chose. The default username is `admin`. Stop the server with Ctrl+C. To recover a forgotten password and clear the local sign-in cooldown, run `manage.py setup_admin --reset` with the same virtual environment.

For a first batch, create a category, product and variant in Products. In Inventory, add a material and a supplier. Create a purchase, save the draft and post it to stock. In Production & Costing, add a recipe for the variant and create a batch with its actual material usage and direct charges. Review the planned versus actual figures before completing the batch. Finished Products and Stock Movements show the stock and cost effects.

In Sales & Orders, create an order, add each item and manually select the batches that fulfill it. Confirm to reserve stock and complete to recognize the sale. Use the completed order to record payments, returns and refunds or open the original invoice. Post operating expenses in Expenses. Use Dashboard and Analytics & Reports to select an inclusive date range and verify profit. Financial Reports includes downloads and print previews.

Run `setup.bat --demo` for first-time Windows setup with sample data. Run `start.bat` to open the local site once it is ready. `stop.bat` asks only this workspace’s managed server to exit. Backups run at startup and on the first authenticated request of a later day while the managed server is running. The seven latest automatic backups are retained, along with all manual backups.

For an online demo, use the [Render hosting guide](docs/HOSTING.md). The Docker service creates its own administrator and demo database on an attached persistent volume.

If the Python launcher is unavailable, set `COSTRA_PYTHON` to the full path of a working Python 3.12 interpreter before running setup. If port 8000 is occupied, pass an alternate port such as `start.bat 8080`.

See the [user guide](docs/USER_GUIDE.md), [demo guide](docs/DEMO_GUIDE.md), [requirements](docs/REQUIREMENTS.md), [financial formulas](docs/FINANCIAL_FORMULAS.md), [database schema](docs/DATABASE_SCHEMA.md), [use cases and data flow](docs/WORKSPACE_DIAGRAMS.md), [architecture](docs/SYSTEM_ARCHITECTURE.md), [technical guide](docs/TECHNICAL_GUIDE.md), [test report](docs/TEST_REPORT.md) and [implementation plan](IMPLEMENTATION_PLAN.md).
