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
python -m scripts.create_admin
```

For the default memory backend this prompts for the first administrator and starts the loopback server in the same process. Use a unique passphrase of 15–256 characters with at least six distinct characters. Password prompts are hidden. For Sheets, follow the separate steps below before starting the server.

Sign in at [the workspace](http://127.0.0.1:8000), [API docs](http://127.0.0.1:8000/docs) or [database health](http://127.0.0.1:8000/api/health). In memory mode the workspace shows Longmont, dated summary cards and an empty count state. Changes last for one process lifetime. Stop with Ctrl+C. Run the offline tests with `python -m pytest -q`.

## Try the catalog and invoice workflow

1. Open Inventory and choose Items, Categories or Units. Administrators can use Add or Edit to open a form. Open Suppliers to add a vendor and contact details.
2. In Inventory, add an item with a category, base unit, preferred supplier, storage area and optional par level. Search, sort, filter or edit the list. Archiving hides a record from new selections and retains history.
3. In Purchases, choose a supplier and invoice date. Choose the item from the dropdown and enter 2 cases at 80 per case. Add more lines if needed and save the invoice. History shows a line cost of 160. If the item is tracked in pounds, its delivered weight and price per pound remain unknown.
4. Filter history by invoice, date, supplier, item or category. Supplier spending links open filtered history. A backdated invoice contributes to spending and keeps the newer purchase price in Inventory.

The base unit of an existing item is permanent. Each purchase line stores its own conversion and price. For purchases on the same date, the most recently entered line determines current cost. On a retry, the form reuses its submission key. A fresh form creates a new submission, and invoice numbers may repeat. Review history before re-entering an invoice after closing or refreshing the page. Stock status uses the latest completed physical count and subsequent manual adjustments. The separate estimated stock column includes later purchases and waste.

The shared navigation uses the supplied Gaia logo. The local brand stylesheet applies pale green to navigation, charcoal to text, leaf green to actions and tomato red to headings. No external image or font service is required.

## Physical counts, waste and reordering

Start Inventory Counts after closing. Select the business date. The signed-in user is recorded automatically. Each session includes the items active when it starts. Enter quantities in the displayed base units by storage area. Use Save draft before leaving, then reopen the session from Count history. Save and review shows missing entries and, where permitted, the valuation. Enter zero for an empty shelf. Completing a session locks its quantities and costs in one repository save.

Count and waste valuations use the most recent convertible purchase price on or before the selected business date, including purchases on that date. An unpriced positive quantity is shown as unknown and excluded from the known-value subtotal. A zero quantity contributes zero value. Historical quantities and cost snapshots remain fixed. Names, units and storage labels on history pages come from the catalog.

In Waste Tracker, select the item, enter the quantity in its base unit and the reason. The signed-in user is recorded automatically. Operations managers and administrators can filter history by date to see known loss amounts and unpriced entries grouped by item, category and reason. Recorded waste leaves completed counts intact.

Reorder List uses the latest completed physical count including corrections and subsequent manual adjustments. Only active items with a known par level and a below-par quantity appear. The suggested quantity is the difference from par, and its estimated price uses the current valid unit cost. Download the supplier-grouped list as CSV or print it from the browser.

## Dashboard and reports

The dashboard uses the restaurant timezone, a Monday-start week, month-to-date spending and waste, and a 14-day purchase trend. The counted value, category breakdown and low-stock table refer to the displayed completed count date. Catalog and par-level labels use their current values. Chart.js is served locally with a table alternative for each chart.

Open Reports, select a report and business-date range, then run it. Valuation lists completed sessions separately. Spending, price history and waste use inclusive date ranges. Price changes compare each convertible purchase with its preceding known base-unit price, including a price before the filter range. Each report has a CSV download for the current selection. Blank numeric cells indicate unavailable values; a blank price change can also indicate the first known price.

Depletion and estimated COGS compare the first and last completed closing counts in the selected range. When several sessions share a business date, the last completed session represents closing stock. Transactions on the opening count date are excluded; transactions on the ending count date are included. Both endpoints must be on distinct dates. Missing counts or missing purchase conversions leave affected quantity calculations unavailable. Negative depletion and waste exceeding depletion are flagged. Unknown costs suppress affected valuation or COGS totals. Known invoice spending can still contribute to COGS when a conversion is missing.

Estimated COGS uses beginning snapshot value plus period spending minus ending snapshot value. Seeded food and beverage categories and non-food supplies are reported separately by permanent category ID. Other and custom categories are unclassified. Reclassifying an item in the catalog affects report grouping. Recorded waste is included in physical depletion and is never deducted again from estimated COGS. Depletion excluding recorded waste may include other losses.

## Repeat the browser workflow check

Use a separate **memory** process with only test records. On macOS, run:

```sh
DATABASE_BACKEND=memory python -m scripts.create_admin --port 8010
```

In a new Windows PowerShell window with the virtual environment active, set `$env:DATABASE_BACKEND = "memory"` and run the same Python command without the environment prefix. Open [the isolated test workspace](http://127.0.0.1:8010). Keep the production spreadsheet and its server separate.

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
5. Stop the server. For a new blank database run `python -m scripts.initialize_sheets`. The initializer checks existing headers, creates missing tabs and headers, then inserts missing reference records. It preserves customized values. If interrupted, rerun the command. Leave unrelated tabs in place.
6. For a **separate demo spreadsheet** only, optionally run `python -m scripts.seed_demo_data` after initialization. This creates a fictional supplier once. Startup never loads demo records.
7. For an existing inventory database, back it up and check the configured ID. Never point this app at the original Longmont Master File. Run `python -m scripts.migrate_rbac --dry-run`, check the target and proposed changes, then run `python -m scripts.migrate_rbac --apply`. Repeat the dry run to verify. The migration expects the original nine inventory headers. It adds missing worksheets, trailing columns and tracking values in empty cells. It rejects incompatible layouts, blank keys on populated rows and duplicate IDs before applying changes. It expands trimmed worksheet grids to fit the new columns and preserves existing IDs and values.
8. Run `python -m scripts.create_admin` once, then start `uvicorn app.main:app --host 127.0.0.1 --port 8000`. Sign in and check /api/health. Sheets requires internet access. Keep one process, one operator and the localhost binding. Stop the app before maintenance or manual spreadsheet edits.

## Authentication foundation

Active accounts with a recognized role at LOC-001 (Gaia Longmont) can sign in. Phase 2 binds session digests to the role at login. Sign in again after upgrading. A changed role invalidates the old session on its next use. If your database predates Phase 4, follow the operational migration instructions before starting this version.

### Role permissions

| Existing feature | Manager | Operations manager | Admin |
| --- | --- | --- | --- |
| Operational dashboard, purchases, counts, waste, reorder and reorder CSV | Yes | Yes | Yes |
| Inventory search and supplier information | Read only | Read only | Manage |
| Edit or complete draft counts | Own | All | All |
| Change completed counts | No | No | No |
| Suppliers page, spending summaries, valuations, reports and report CSVs | No | Yes | Yes |
| User Management, category and unit maintenance, API docs and database health | No | No | Yes |

Managers can see supplier contacts in Inventory, invoice lines and prices in Purchases, and estimated order costs in Reorder List. Deliveries use the existing purchase form. Count drafts are the only editable operational drafts. New counts and waste entries store the authenticated UUID in counted_by and recorded_by. Legacy names remain visible. A typed name cannot establish draft ownership, so only operations managers and admins can update legacy drafts.

The grants in `app/permissions.py` also reserve permissions for planned features. The correction queue is available to all three roles. Approval, manual adjustments and the audit viewer require administrator permissions. Test the roles with `python -m pytest tests/test_permissions.py -q`. The tests create temporary users only in memory.

Keep the spreadsheet private to the operator and service account. Do not distribute the key or database to staff. The CLI refuses an existing administrator, even if inactive. Keep the initial password safe.

### User Management

Open **Settings** from the sidebar or tap your profile at the top of any workspace page. Everyone can change their password or sign out here. On phones, use the bottom bar for frequent tasks and **More** for the full menu.

As an administrator, choose **Settings → [User Management](http://127.0.0.1:8000/users)**. No additional migration is required for Phase 3. Stop any older server before restarting the updated application.

1. Choose **Create account** and enter the full name, unique username, optional unique email and role. The default is Manager. All accounts are assigned to Gaia Longmont.
2. Choose a unique temporary password of 15–256 characters with at least six distinct characters. Confirm the action. Give the password to the intended person privately. The app does not send email or display saved passwords.
3. On first login the user must choose a different password and then sign in again. **Reset password** on another account repeats this process and immediately revokes existing sessions. Use **Change password** for your own account.
4. Search by name, username or email and combine role and status filters. Dates use the configured local timezone. **Edit** changes profile details or role. Changing a role signs the account out. **Revoke sessions** signs the account out without changing its password.
5. **Deactivate** blocks sign-in and preserves the UUID and history. **Activate** restores sign-in without restoring sessions. The app refuses to deactivate or demote the last active administrator. Keep a second trusted administrator with verified access if you need password recovery.

Every action requires confirmation. If another administrator changed the same account, reload and review it before resubmitting. The backend batches account changes with session revocations and audit events. After a storage error, verify the account, sessions and audit records before retrying. Run `python -m pytest tests/test_users.py -q` for offline coverage.

### Session and storage limits

- Users stores UUIDs and Argon2id hashes. Locations contains the Denver timezone. Sessions stores SHA-256 digests of random cookies. Audit_Log records bootstrap and authentication events. The application blocks audit overwrites. Spreadsheet editors can still change records.
- Session lifetime is absolute, configured via SESSION_HOURS (default 12, range 1–720). Logout revokes the current session. Password changes revoke all sessions. Expired cookies stop working immediately. Expired rows are marked revoked if presented and otherwise remain in Sheets.
- Protected requests batch-read users, locations and sessions. Activity writes occur at most once per five minutes per session. Single-process locking cannot coordinate other processes or human edits. Sheets quotas, latency and growing session and audit tabs limit capacity. If a write outcome is unclear, check affected rows and audit events before retrying.
- Login and password changes share a process-wide limit of ten attempts per minute. Restarting resets the limiter and CSRF signing key. Reload open forms after restart. Browser writes use a hidden csrf field or the X-CSRF-Token header from the page meta tag. Swagger writes also require that header. Use the application forms for changes.
- Cookies are HttpOnly, SameSite=Lax and Secure on HTTPS. Stay on loopback. Do not expose this server publicly.

## Phase 4 operational accountability

For existing Sheets installations, stop the server and back up the separate inventory database. Verify the configured spreadsheet ID. Never run maintenance against the Longmont Master File. Review the target title and proposed changes before applying.

```sh
python -m scripts.migrate_rbac --dry-run
python -m scripts.migrate_rbac --apply
python -m scripts.migrate_rbac --dry-run
```

The last preview should report a current schema. New memory instances and newly initialized databases already include these fields. The migration adds Correction_Requests and Inventory_Adjustments and extends Purchases, Count_Sessions, Count_Items and Waste. All existing rows default to LOC-001. Legacy user names stay intact. Only matching user IDs can populate ownership. For older rows the current unit abbreviation is the best available snapshot. Missing historical values cannot be reconstructed reliably. New submissions record the authenticated UUID and base unit. Count completion records the submitting user separately from the draft owner. Purchases and waste post immediately. Only count drafts have an editing workflow.

### Correct a quantity

1. In purchase history, completed count details or waste history choose **Request correction**. Verify the selected line, enter the replacement quantity in the displayed unit and explain why. Zero reverses the line. A new item or configuration proposal can be submitted from **Correction Requests**. Configuration requests require operations or administrator access.
2. Managers see their own requests. Operations managers and admins can review all requests. Only admins can approve or reject. Supply resolution notes and confirm the decision. A pending line cannot receive a second request. A reviewed request cannot be applied again. Submit a fresh request to revise an approved quantity.
3. Approval records a signed adjustment linked by request ID and the approval event in the same batch. The request retains the original entity ID. Views use the latest approved replacement without rewriting the original transaction. Purchase totals scale proportionally at the original price and conversion. Counts and waste retain snapshot prices. Reversing a purchase updates the reference price for future activity. Posted snapshots stay fixed. Other invoice errors can be handled by reversing the line and posting the correct replacement separately. Approval of a catalog proposal records a decision only. Apply the configuration change separately.

### Stock and activity

- **Inventory** shows the adjusted count and a separate estimate adding convertible purchases and subtracting waste after the closing count date through today. Missing conversions leave the estimate blank. Unrecorded consumption is unknown. A correction to a transaction before the last count affects its reporting period but does not change a later physical count.
- **Correction Requests → Manual stock adjustment** accepts signed base-unit changes with a reason. A completed count is required. Manual changes affect adjusted count, dashboard value and reorder recommendations until the next physical close. Historical valuation reports remain tied to physical snapshots. Linked corrections are never added a second time as manual changes.
- **Audit Logs** filters by local date range, user, role, action and entity type. Expand an event for before and after fields and references. This is application-level accountability. Direct spreadsheet editors can alter records. Investigate any uncertain batch result or mismatched request and adjustment before retrying. Keep a single application process.
- Run `python -m pytest tests/test_corrections.py -q` for offline correction and migration coverage.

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

## Phase 5 verification

See [Testing and security review](SECURITY_REVIEW.md) for the route matrix, browser coverage, Sheets failure scenarios and remaining deployment limits. After activating the virtual environment, run the complete offline suite with `python -m pytest -q`. New HTTP methods or paths must be classified in `tests/test_route_matrix.py`.

## Troubleshooting and limits

- **Unavailable database** — Verify the spreadsheet ID, key path, Editor sharing, enabled API and connectivity. After quota errors, wait before retrying. An inaccessible or missing tab can also cause a read failure. Run initialization with the app stopped.
- **Header mismatch** — Compare the first row to app/schemas/database.py. Inspect a backup before correcting an existing sheet. The initializer refuses to replace mismatched headers.
- **Port in use** — Stop the other local server or use another localhost port.
- **Missing records after restart** — Check DATABASE_BACKEND. Memory is intentionally ephemeral.
- **Scale** — Reads load whole requested tabs. The health check reads inventory, correction and adjustment tables. Sheets quotas, worksheet grid capacity and growing history limit the size of this design.
- **Access** — Designed for a trusted local operator. Host filtering complements loopback binding. Keep access on this device.
