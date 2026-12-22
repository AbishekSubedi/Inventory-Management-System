# Gaia Inventory testing and security review

## Scope and result

The local review covered 57 protected HTTP method and path combinations, the two public login methods and the static asset mount. The offline suite passed 80 tests. The suite uses isolated memory repositories and simulated Sheets API calls. No live database, production credentials or original Longmont Master File were needed. This review covers the current single-location code and does not certify a production deployment.

### Access matrix

The automated route inventory compares the actual FastAPI registration with an independent expected list. A new method or path fails the inventory test until its access is classified. The documentation routes include both GET and HEAD.

| Minimum access | Number | Scope |
| --- | ---: | --- |
| Signed-in manager | 18 | Dashboard, password change, logout, inventory, purchases, counts, waste, reorder page and CSV, correction queue and submissions |
| Operations manager | 3 | Suppliers page, report page and report CSV |
| Administrator | 36 | Catalog writes including archive and reactivation, categories, units, accounts, correction decisions, adjustments, audit, health, API docs and schema |
| Total protected | 57 | Each tested anonymously and with each of the three roles |

Anonymous API calls require login. Protected browser GETs redirect to login. Restricted roles receive 403. State-changing requests require CSRF validation. The route matrix uses empty bodies or missing IDs for write authorization checks, so an allowed route can reach normal validation without changing a real record. Separate workflow tests cover successful writes, draft ownership, posted-record preservation, stale edits, revocation, duplicate decisions and last-admin protection.

### Browser checks

Headless Chrome used a temporary server on loopback, synthetic data and separate sessions for each role. Checks at 1280 and 390 pixels covered sign-in, password visibility, navigation, authorized pages, inventory search, financial visibility, draft and completed count controls, adjustment visibility, sign-out and document overflow. No uncaught page errors, content policy violations or horizontal document overflow were observed. Wide tables and mobile navigation retain internal scrolling. This was viewport emulation, not a physical-device or accessibility audit.

To repeat manually, start the memory server with `python -m scripts.create_admin --port 8010` on an unused port. Create a manager and operations manager in User Management. Use separate browser profiles and change both temporary passwords. Compare navigation to the README role table. Submit a purchase and draft count as manager. Verify that a second manager can only read the first draft, and operations can edit it. Verify that only the admin can review a correction decision and view its audit event. Stop the memory server after testing.

### Sheets and migrations

- The adapter batch-reads worksheet values and writes literal values in RAW mode. Authentication records use password hashes and role-bound session token digests. The offline adapter test exercised first login, forced password change, persistence across app instances, role reassignment and revocation.
- A timeout or an incomplete row acknowledgement triggers readback of every intended record. Missing or divergent records cause a storage error. The write is never blindly replayed. An unverified result still needs operator reconciliation.
- Mock migrations covered dry run, apply, repeat, header mismatch, duplicate and missing IDs, narrow grids, preserved source cells, master-title refusal and lost acknowledgement. A migration with an uncertain outcome must be followed by another dry run. Do not assume that it failed.
- Before a live rollout, back up the inventory database, verify the configured file ID and service account sharing, stop all writers and follow the [migration procedure](README.md#phase-4-operational-accountability). Check the result on a disposable copy first. The title check cannot identify a renamed master workbook. Keep the original unshared with the service account.

## Remaining limitations

1. Bind only to loopback on a trusted device. HTTP on localhost lacks transport encryption. Secure cookies are enabled for HTTPS requests. Cookies are scoped by host, so multiple local instances on different ports can interfere with each other's sign-in. Use separate browser profiles for preview and regular work.
2. The process lock, login limiter and CSRF key belong to one server process. Run one worker. A restart resets the limiter and requires open forms to reload. The shared rate limit can temporarily delay other operators. Requests already authorized can finish while an account is being revoked.
3. Sheets reads load entire requested tabs. Quotas, latency, grid capacity and large migration batches are practical limits. There is no cross-process transaction isolation, automatic archival or tamper-proof log. Direct editors can change credentials, permissions, history and audit entries. Keep access restricted and protect backups as carefully as the database.
4. LOC-001 is the only supported site. Do not load multiple locations into this workbook. Legacy unit labels reflect the values available during migration, and unverified historical owners remain unknown. Physical counts, movement estimates and historical valuations follow the [Phase 4 rules](README.md#phase-4-operational-accountability).
5. Admin-created temporary passwords require private delivery. There is no email recovery, MFA or separate temporary-password deadline. Keep a second verified administrator for recovery. A forced password change still applies after reactivation.
6. The normal application uses local scripts and a restrictive content policy. FastAPI's administrator-only Swagger and ReDoc pages use external assets and are excluded from that script policy. Their HTTP access was tested, not availability of remote assets. The test client emits a Starlette/httpx deprecation warning. Package consistency checks do not establish dependency security.
7. Live Google API permissions, real quota behavior, deployment TLS and production-scale performance were not exercised. No live migration was performed.

## Repeatable checks

Run from the repository root in the activated virtual environment.

```sh
python -m pytest -q
python -m pytest tests/test_route_matrix.py tests/test_storage_review.py -q
python -m pip check
git diff --check
```

Browser testing was a separate local check. The automated Python tests do not require Chrome or Playwright.

Review references include the OWASP [authorization](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) and [session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) guides and Google's [Sheets API limits](https://developers.google.com/workspace/sheets/api/limits).
