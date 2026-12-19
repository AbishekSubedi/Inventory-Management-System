# Gaia Inventory

Local restaurant inventory management for Gaia Masala & Burger in Longmont, Colorado. The local application supports category, unit, supplier and item maintenance, multi-line purchase entry and purchase history. Physical counts, waste tracking and reorder recommendations are available. The dashboard and Reports page provide dated summaries and CSV downloads.

## Local setup

Install Python 3.12 and Git. Run these commands from the repository root.

**macOS (zsh)**

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

**Windows (PowerShell)**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

If PowerShell blocks activation, invoke the virtual environment's Scripts/python.exe directly. Copy the example only on first setup. Existing environment variables take precedence over .env.

**Start and verify** (both platforms, with the environment active)

```sh
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open [the workspace](http://127.0.0.1:8000), [API docs](http://127.0.0.1:8000/docs) or [database health](http://127.0.0.1:8000/api/health). In memory mode the workspace shows Longmont, dated summary cards and an empty count state. Changes last for one process lifetime. Stop with Ctrl+C. Run the offline tests with `python -m pytest -q`.

## Try the catalog and invoice workflow

1. Open Settings to manage categories or units. Open Suppliers to add a vendor and contact details.
2. In Inventory, add an item with a category, base unit, preferred supplier, storage area and optional par level. Search, sort, filter or edit the list. Archiving hides a record from new selections and retains history.
3. In Purchases, choose a supplier and invoice date. Choose the item from the dropdown and enter 2 cases at 80 per case. Add more lines if needed and save the invoice. History shows a line cost of 160. If the item is tracked in pounds, its delivered weight and price per pound remain unknown.
4. Filter history by invoice, date, supplier, item or category. Supplier spending links open filtered history. A backdated invoice contributes to spending and keeps the newer purchase price in Inventory.

The base unit of an existing item is permanent. Each purchase line stores its own conversion and price. For purchases on the same date, the most recently entered line determines current cost. On a retry, the form reuses its submission key. A fresh form creates a new submission, and invoice numbers may repeat. Review history before re-entering an invoice after closing or refreshing the page. Quantity and stock status come from the latest completed physical count when present.

The shared navigation uses the supplied Gaia logo. The local brand stylesheet applies pale green to navigation, charcoal to text, leaf green to actions and tomato red to headings. No external image or font service is required.

## Physical counts, waste and reordering

Start Inventory Counts after closing. Select the business date and enter the counter’s name. Each session includes the items active when it starts. Enter quantities in the displayed base units by storage area. Use Save draft before leaving, then reopen the session from Count history. Save and review shows missing entries and the valuation. Enter zero for an empty shelf. Completing a session locks its quantities and costs in one repository save.

Count and waste valuations use the most recent convertible purchase price on or before the selected business date, including purchases on that date. An unpriced positive quantity is shown as unknown and excluded from the known-value subtotal. A zero quantity contributes zero value. Historical quantities and cost snapshots remain fixed. Names, units and storage labels on history pages come from the catalog.

In Waste Tracker, select the item, enter the quantity in its base unit, reason and operator. Filter history by date to see known loss amounts and unpriced entries grouped by item, category and reason. Recorded waste leaves completed counts intact.

Reorder List uses the latest completed physical count. Only active items with a known par level and a below-par quantity appear. The suggested quantity is the difference from par, and its estimated price uses the current valid unit cost. Download the supplier-grouped list as CSV or print it from the browser.

## Dashboard and reports

The dashboard uses the restaurant timezone, a Monday-start week, month-to-date spending and waste, and a 14-day purchase trend. The counted value, category breakdown and low-stock table refer to the displayed completed count date. Catalog and par-level labels use their current values. Chart.js is served locally with a table alternative for each chart.

Open Reports, select a report and business-date range, then run it. Valuation lists completed sessions separately. Spending, price history and waste use inclusive date ranges. Price changes compare each convertible purchase with its preceding known base-unit price, including a price before the filter range. Each report has a CSV download for the current selection. Blank numeric cells indicate unavailable values; a blank price change can also indicate the first known price.

Depletion and estimated COGS compare the first and last completed closing counts in the selected range. When several sessions share a business date, the last completed session represents closing stock. Transactions on the opening count date are excluded; transactions on the ending count date are included. Both endpoints must be on distinct dates. Missing counts or missing purchase conversions leave affected quantity calculations unavailable. Negative depletion and waste exceeding depletion are flagged. Unknown costs suppress affected valuation or COGS totals. Known invoice spending can still contribute to COGS when a conversion is missing.

Estimated COGS uses beginning snapshot value plus period spending minus ending snapshot value. Seeded food and beverage categories and non-food supplies are reported separately by permanent category ID. Other and custom categories are unclassified. Reclassifying an item in the catalog affects report grouping. Recorded waste is included in physical depletion and is never deducted again from estimated COGS. Depletion excluding recorded waste may include other losses.

## Repeat the browser workflow check

Use a separate **memory** process with only test records. On macOS, run:

```sh
DATABASE_BACKEND=memory uvicorn app.main:app --host 127.0.0.1 --port 8010
```

In a new Windows PowerShell window with the virtual environment active, set `$env:DATABASE_BACKEND = "memory"` and run the same uvicorn command. Open [the isolated test workspace](http://127.0.0.1:8010). Keep the production spreadsheet and its server separate.

1. Create a rice item in pounds with par 12. Enter a purchase dated yesterday for 10 lb at $2/lb.
2. In Chrome’s device toolbar select a phone viewport around 390 pixels wide. Start yesterday’s count. Review a blank quantity to see completion disabled. Return to entry, enter 10, save the draft, refresh and complete it.
3. Purchase another 4 lb at $2 today. Complete today’s count with 3.5 lb. Record 1 lb of spillage today.
4. Check the reorder list for 8.5 lb and $17. In Reports, select depletion from yesterday through today. Expect 10.5 lb of depletion and 9.5 lb excluding recorded waste. Download the CSV. Estimated food COGS for the same two counts is $21.
5. Open Dashboard. The latest count should be worth $7, with one item below par. Check the spending trend, supplier and category charts, and their expandable amount tables. The waste entry should show a $2 loss.
6. Stop the test server with Ctrl+C. Run `python -m pytest -q` for the offline regression suite. Browser verification uses device emulation; physical device access still requires authentication and network security.

## Google Sheets setup

1. Create or select a project in Google Cloud Console. Under APIs & Services → Library, enable the Google Sheets API.
2. Under IAM & Admin → Service Accounts, create a service account. Spreadsheet access comes from sharing the file. Under the account's Keys tab, create a JSON key and store it locally as credentials/service_account.json. Keep it out of Git and backups shared with others.
3. Create a blank Google spreadsheet named **Gaia Inventory Database — Longmont**. Share it as Editor with the JSON key's client_email. Copy the ID between /d/ and /edit in its URL.
4. In .env set DATABASE_BACKEND=sheets, GOOGLE_SHEETS_ID to that ID and GOOGLE_SERVICE_ACCOUNT_FILE=credentials/service_account.json. Paths may also be absolute. Only backend code opens the key.
5. Stop the server, then run `python -m scripts.initialize_sheets`. The initializer checks existing headers, creates missing tabs and headers, then inserts missing reference records. It preserves customized values. If interrupted, rerun the command. Leave unrelated tabs in place.
6. For a **separate demo spreadsheet** only, optionally run `python -m scripts.seed_demo_data` after initialization. This creates a fictional supplier once. Startup never loads demo records.
7. Restart Uvicorn and check /api/health. Sheets requires internet access. Keep one process, one operator and the localhost binding. Stop the app before maintenance or manual spreadsheet edits.

## Architecture and files

| Path | Responsibility |
| --- | --- |
| app/main.py, config.py, dependencies.py | Application factory, environment validation and repository selection |
| app/routers/ | Dashboard, health, catalog, purchases, counts, waste, reorder and reports routes |
| app/services/ | Catalog rules, count and waste snapshots, reorder recommendations and reporting calculations |
| app/schemas/database.py | Ordered worksheet schemas and initial reference values |
| app/repositories/base.py | Permanent-key repository contract and batch validation |
| app/repositories/memory_repository.py | Isolated development storage |
| app/repositories/sheets_repository.py | Key-to-row mapping, raw batch writes and outcome verification |
| app/integrations/google_sheets.py | Service account connection, timeouts and bounded read retries |
| app/templates/base.html, dashboard.html | Shared navigation shell and foundation page |
| app/assets/layout.css, app/static/css/layout.css | Tailwind source and locally served compiled CSS |
| scripts/ | Non-destructive initialization and explicit demo seeding |
| tests/ | Offline repository, HTTP workflow, reporting and error-handling regressions |

Items, Purchases, Count_Sessions, Count_Items, Waste, Suppliers, Categories, Units and Settings use the requested columns in order. The first column is the permanent record key. The storage_areas setting holds a JSON list. Blank cells round-trip as empty strings. The repository stores application values as text to preserve identifiers, decimal precision and literal user input. Domain services validate numeric inputs and use Decimal for inventory calculations.

Save operations upsert complete records by key. A service can hold the repository lock across a read, validation and batch save. Sheets sends related cell updates in one API operation. On an uncertain outcome the adapter reads the keys back before reporting failure. Retrying the same records with the same keys is safe under the one-process assumption. A future PostgreSQL adapter can implement the same read/save interface with transactions and primary keys. Move multi-step operations into database transactions before supporting multiple workers.

The compiled CSS is included. To rebuild after changing templates or CSS, use Node/npm and run:

```sh
npx --yes tailwindcss@3.4.17 -i app/assets/layout.css -o app/static/css/layout.css --content "./app/templates/*.html" --minify
```

## Troubleshooting and limits

- **Unavailable database** — Verify the spreadsheet ID, key path, Editor sharing, enabled API and connectivity. After quota errors, wait before retrying. An inaccessible or missing tab can also cause a read failure. Run initialization with the app stopped.
- **Header mismatch** — Compare the first row to app/schemas/database.py. Inspect a backup before correcting an existing sheet. The initializer refuses to replace mismatched headers.
- **Port in use** — Stop the other local server or use another localhost port.
- **Missing records after restart** — Check DATABASE_BACKEND. Memory is intentionally ephemeral.
- **Scale** — Reads load whole requested tabs. The foundation health check reads all nine tables. Sheets quotas, worksheet grid capacity and growing history limit the size of this design.
- **Access** — Designed for a trusted local operator. Host filtering complements loopback binding. Authentication and network security are required before access from another device.
