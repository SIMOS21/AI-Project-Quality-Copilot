# Task 002A Result

## Status

COMPLETED

Backend-only authentication, users, and RBAC layer built on top of the
validated Task 001B foundation, inside this isolated Claude
code-execution environment. Nothing was recreated from zero; the
existing `backend/`, `docker-compose.yml`, health checks, and
Docker/pgvector setup from Task 001B are untouched except where this
task's scope explicitly required a small addition (see "Files
modified").

## Files created

```
backend/app/db/base.py
backend/app/models/user.py
backend/app/core/security.py
backend/app/repositories/user_repository.py
backend/app/schemas/auth.py
backend/app/schemas/user.py
backend/app/services/auth_service.py
backend/app/services/user_service.py
backend/app/api/dependencies/__init__.py
backend/app/api/dependencies/auth.py
backend/app/api/dependencies/permissions.py
backend/app/api/v1/auth.py
backend/app/api/v1/users.py
backend/app/cli/__init__.py
backend/app/cli/create_admin.py
backend/alembic.ini
backend/migrations/env.py
backend/migrations/script.py.mako
backend/migrations/versions/0e698d760a57_create_users.py
backend/tests/test_auth_register.py
backend/tests/test_auth_login.py
backend/tests/test_auth_me.py
backend/tests/test_users_rbac.py
backend/tests/utils.py
backend/README.md
docs/ai/reports/TASK_002A_RESULT.md
```

## Files modified

```
backend/app/core/config.py       (+ JWT/password/admin-bootstrap settings)
backend/app/main.py              (+ global HTTPException / RequestValidationError handlers)
backend/app/api/v1/__init__.py   (+ auth, users routers)
backend/app/api/v1/health.py     (unrelated mypy-only fix: explicit generic type param)
backend/app/models/__init__.py   (docstring update)
backend/app/repositories/__init__.py  (docstring update)
backend/app/services/__init__.py      (docstring update)
backend/pyproject.toml           (+ pydantic mypy plugin)
backend/requirements.txt         (+ pwdlib[argon2], pyjwt, email-validator)
backend/.env.example             (+ JWT/password/admin-bootstrap vars)
backend/tests/conftest.py        (+ JWT_SECRET_KEY test env, db_session, make_user fixtures)
frontend/Dockerfile              (npm install -> npm ci; explicitly permitted foundation cleanup)
README.md                        (+ Authentication section, migration/admin-CLI steps, links to backend/README.md)
```

No project CRUD, document upload, quality analysis, RAG, chatbot,
semantic cache, report, or audit-log business features were touched.
No frontend login page was created.

## Database migration

One migration: `0e698d760a57_create_users.py` — creates `users` with
a UUID primary key, unique `email`, Argon2 `password_hash`, a `role`
column restricted by an explicit `CHECK` constraint to the four
supported roles, `is_active`, and timezone-aware
`created_at`/`updated_at`. `downgrade()` drops only the index and the
table created by `upgrade()` — there is no separate database-level
enum type to clean up, since `role` is stored as `VARCHAR` + `CHECK`
rather than a native PostgreSQL `ENUM`.

**Validated in this environment** against a temporary SQLite database
(Docker/PostgreSQL are not available here — see "Local checks still
required"):

```
alembic upgrade head     ->  users table created
alembic downgrade -1     ->  users table (and its index) dropped
alembic upgrade head     ->  users table created again
```

All three ran cleanly, twice (once during initial development, once
again as a final check after the enum-serialization fix described
below).

### A real bug this validation caught

While manually exercising `app.cli.create_admin` against the
Alembic-created schema (not just the pytest/SQLite schema), the insert
failed: `CHECK constraint failed: ck_users_role`. Root cause:
SQLAlchemy's `Enum` column type stores each Python enum member's
**name** (`"ADMINISTRATOR"`) by default, not its **value**
(`"administrator"`). The migration's hand-written `CHECK` constraint
correctly used the lowercase values from the task spec, but the ORM
model didn't yet tell SQLAlchemy to serialize by value — so it
disagreed with its own migration. This passed silently in `pytest`
because `Base.metadata.create_all()` auto-generates its own CHECK
constraint from the *same* (mismatched) model, so the two happened to
agree with each other there, just not with the real migration.

Fixed by adding `values_callable` to the `role` column's `Enum(...)`
so it serializes by `.value`. Added a dedicated regression test
(`test_register_stores_role_as_lowercase_value_not_member_name`) that
checks the **raw stored column value** via a direct SQL query — not
just the API response — specifically because the API-response check
alone would not have caught this class of bug (Pydantic always
serializes the enum by `.value` regardless of what's actually stored).
Re-ran the full Alembic upgrade/downgrade/upgrade cycle and the entire
pytest suite afterward; both are reflected in the results below.

## Endpoints implemented

| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/api/v1/auth/register` | — | Always `role=project_member`, `is_active=true`. `role` in the body → 422 (rejected as an unknown field). |
| POST | `/api/v1/auth/login` | — | JSON body (not OAuth form). Unknown email / wrong password / inactive account → identical `401 INVALID_CREDENTIALS`. |
| GET | `/api/v1/auth/me` | Bearer | Loads the user from the database on every call. |
| GET | `/api/v1/users` | Bearer, administrator | Pagination (`page`, `page_size`, max 100) + `role`/`is_active`/`search` filters. |
| GET | `/api/v1/users/{user_id}` | Bearer, administrator | 404 `USER_NOT_FOUND` if absent. |
| PATCH | `/api/v1/users/{user_id}/role` | Bearer, administrator | Self-block (403) + last-active-admin guard (409). |
| PATCH | `/api/v1/users/{user_id}/status` | Bearer, administrator | Self-block (403) + last-active-admin guard (409). |

`/api/v1/health` (Task 001B) is unchanged and still passes all 7 of
its existing tests.

## Security controls

- **Passwords**: Argon2 via `pwdlib`; hash never appears in any API
  response or log line (dedicated tests assert this).
- **JWT**: `HS256` (configurable), `sub`/`iat`/`exp`/`jti` claims, UTC
  timestamps. `JWT_SECRET_KEY` has **no application default** —
  `Settings` requires it explicitly, so the app refuses to start
  without one. `.env.example` ships an 85-character, clearly-labeled
  development-only placeholder.
- **Token validation**: expired, malformed, bad-signature,
  missing-subject, and invalid-UUID-subject tokens are all normalized
  to a single `TokenError` → `401 INVALID_TOKEN`, so the response
  never reveals which case occurred.
- **Fresh-load authorization**: `get_current_user` loads the user from
  the database on every request — a deleted, missing, or deactivated
  user cannot stay authorized on an old (still cryptographically
  valid) token. Verified by test.
- **Login enumeration mitigation**: an unknown email still runs a
  dummy Argon2 verification before returning the generic 401, keeping
  timing comparable to a "wrong password" response.
- **RBAC**: `require_roles(...)` (and its `require_administrator`
  alias) sit on top of `get_current_user`, so missing/invalid auth is
  always `401` and only an authenticated user with the wrong role gets
  `403` — never the reverse.
- **Self-modification / last-admin guards**: an administrator cannot
  change their own role or deactivate themselves through the admin
  endpoints (`403 CANNOT_MODIFY_SELF`); no change may leave the system
  with zero active administrators (`409 LAST_ACTIVE_ADMINISTRATOR`).
  See "Deviations" for how the second guard is tested.
- **No secrets in validation errors**: a global `RequestValidationError`
  handler was added in `main.py` so 422 responses report only field
  location + message, never the submitted value — otherwise FastAPI's
  default behavior would echo a rejected password straight back to the
  client.
- **Standard error envelope everywhere**: a global `HTTPException`
  handler formats every raised error (401/403/404/409/422/503) into
  the same `{"success": false, "error": {"code", "message", "details"}}`
  shape, so no route re-implements error formatting or risks leaking
  exception internals.
- **Race-safe registration**: a duplicate-email `IntegrityError` from a
  concurrent insert is caught and converted to the same
  `EMAIL_ALREADY_EXISTS` response as the pre-insert check, rather than
  a raw 500.
- **No `create_all()` at startup**: tables are only ever created via
  Alembic in the running application; tests create isolated SQLite
  schemas explicitly, per the task's own rule.
- **Admin bootstrap is explicit and idempotent**: `python -m app.cli.create_admin`
  never runs automatically; re-running it against an existing
  administrator is a safe no-op; it refuses to touch an existing
  *non*-administrator account at the same email; it never prints the
  password or its hash. All three behaviors were manually verified
  against a real (Alembic-migrated) SQLite database in this session.

## Commands executed

```
ruff check app tests
ruff format --check app tests
mypy app
pytest -v
alembic upgrade head
alembic downgrade -1
alembic upgrade head
pip-audit -r requirements.txt
python -m app.cli.create_admin   (manual, 3 scenarios: missing env, first run, idempotent re-run, non-admin collision)
```

## Test results

**42 passed, 0 failed** (`pytest -v`), covering all 29 required items
plus additional coverage:

- Registration (8 tests, items 1–7): 201, role always `project_member`,
  password stored hashed *and* confirmed via a raw-value regression
  test (see the bug above), hash never returned, duplicate email
  (different casing) → 409, weak password → 422, `role` in body → 422.
- Login (5 tests, items 8–12): valid credentials → token; wrong
  password / unknown email / inactive user all → identical generic
  401; password and token confirmed absent from both the response body
  and captured log records.
- Token / `/auth/me` (7 tests, items 13–18): valid token; missing
  token; invalid token; expired token; malformed-UUID-subject token;
  token for a nonexistent user; token for a user deactivated after
  issuance — all → 401 with the correct code.
- RBAC and users (15 tests, items 19–27 plus extras): administrator
  can list/get users; project member cannot list (403); administrator
  can change another user's role/status; administrator cannot change
  their own role or deactivate themselves (403
  `CANNOT_MODIFY_SELF`); a deactivated user's existing token stops
  working; pagination metadata (`page`, `page_size`, `total`, `pages`)
  is correct; list/detail responses never expose `password_hash`;
  last-active-administrator protection (see "Deviations" below);
  demoting one of *two* active administrators is correctly allowed.
- Regression (7 tests, items 28–29): all pre-existing `/api/v1/health`
  tests, plus root (`/`) and unknown-route (404) tests, still pass
  unchanged.

Dependency checks are mocked only for the health-check tests (`MagicMock`
DB/Redis, unchanged from Task 001B). Auth/RBAC tests run against a
real, isolated in-memory SQLite database created fresh per test
(`Base.metadata.create_all()` + a `StaticPool` connection), exercising
real Argon2 hashing, real JWT encode/decode, and the real repository —
no PostgreSQL or Redis server is required, and nothing in the
authentication path is mocked away.

```
tests/test_auth_register.py  8 passed
tests/test_auth_login.py     5 passed
tests/test_auth_me.py        7 passed
tests/test_users_rbac.py    15 passed
tests/test_health.py         7 passed
============================== 42 passed, 1 warning ==============================
```

(The one warning is the pre-existing, non-blocking Starlette
`httpx`/`httpx2` deprecation notice from Task 001, unrelated to this
task.)

`ruff check app tests`: **0 issues.** `ruff format --check app tests`:
**43 files already formatted.** `mypy app`: **0 issues, 35 source
files** (required adding the `pydantic.mypy` plugin — without it, mypy
treats every `BaseSettings` field without a default as a missing
required constructor argument, which is a false positive for
pydantic-settings' actual runtime behavior). `pip-audit -r requirements.txt`:
**no known vulnerabilities** across all backend dependencies,
including the three added for this task (`pwdlib[argon2]`, `pyjwt`,
`email-validator`).

## Docker checks completed

None — Docker is not available in this execution environment
(confirmed: `docker` is not on `PATH`). All validation above ran
directly against the Python virtual environment and a temporary
SQLite database standing in for PostgreSQL.

`docker-compose.yml` was re-parsed with PyYAML after this task (it was
not otherwise modified — the new `JWT_SECRET_KEY` etc. settings reach
the `backend` container automatically through the existing
`env_file: ./backend/.env` directive from Task 001B) and remains valid
YAML with all four Task 001B services and health checks intact.

## Local checks still required

- `docker compose exec backend alembic upgrade head` /
  `downgrade -1` / `upgrade head` against real PostgreSQL — validated
  here only against SQLite. The migration uses only portable DDL
  (`Uuid`, `String`, `Boolean`, `DateTime(timezone=True)`,
  `UniqueConstraint`, `CheckConstraint`, a plain index), so it is not
  expected to behave differently on Postgres, but this has not been
  executed against a live Postgres instance.
- `docker compose exec backend python -m app.cli.create_admin` inside
  the actual container — the CLI's logic and all three of its code
  paths (missing env, first creation, idempotent re-run, non-admin
  email collision) were exercised directly in this environment against
  SQLite, but not through the container.
- End-to-end verification with `curl`/`Invoke-RestMethod` against the
  running Docker stack (register → login → `/auth/me` →
  admin-list-users), following the example PowerShell requests in
  `backend/README.md`.
- `docker compose build backend` — not run; Docker unavailable here.

## Deviations

- **`backend/app/api/dependencies/permissions.py` has `require_roles(...)`
  and `require_administrator`, but no separate `require_active_user(...)`.**
  The task listed these as illustrative examples ("such as"). Active-status
  enforcement already lives inside `get_current_user` (an inactive
  user's token is rejected with 401 before any role check runs), so a
  second, separate active-user dependency would be redundant — adding
  one risked implying there are authenticated-but-inactive users
  reachable elsewhere in the dependency graph, which is not the case.
- **HTTP status codes for `CANNOT_MODIFY_SELF` and `LAST_ACTIVE_ADMINISTRATOR`**
  were not specified exactly by the task (only `USER_NOT_FOUND` → 404
  was explicit). Chose `403 Forbidden` for the self-modification block
  (an authenticated administrator, forbidden from this specific
  action) and `409 Conflict` for the last-admin guard (the request is
  well-formed but conflicts with a system invariant).
- **"Last active administrator" protection is tested at the service
  layer, not through the live HTTP API.** Walking through the math:
  `require_administrator` only lets an *active* administrator through,
  so whenever the acting admin differs from the target, the actor is
  itself always counted as a second active administrator — the guard
  condition (`count_active_administrators() <= 1`) can then never be
  true. The only single-admin scenario reachable via the API is a sole
  administrator targeting *themselves*, which the separate
  `CANNOT_MODIFY_SELF` check already blocks first. So the guard exists
  as defense-in-depth (e.g. against future removal of the self-check,
  or a race between concurrent requests) rather than as something a
  normal multi-step API flow can trigger — it's tested by calling
  `change_role`/`change_status` directly with a constructed differing
  actor, which is where the logic actually lives. This is documented
  in the module docstring of `tests/test_users_rbac.py` as well.
- **`role` is stored as `VARCHAR` + `CHECK`, not a native PostgreSQL
  `ENUM` type** — carried over from the design already noted in
  `app/models/user.py`'s module docstring, so `Base.metadata.create_all()`
  keeps working identically on SQLite for tests, and so the
  migration's `downgrade()` only has to drop one table (no separate
  `DROP TYPE`).
- **`id`, `created_at`, `updated_at` use Python-side defaults**
  (`uuid.uuid4`, `datetime.now(UTC)`) rather than database-generated
  values, for the same SQLite/PostgreSQL portability reason — explicitly
  one of the two options the task allowed.
- **`pip-audit` was used** (installed ad hoc, not added to
  `requirements-dev.txt`) to check dependencies for known
  vulnerabilities, since the task asked for this but didn't name a
  specific tool and none was already present in the environment from
  earlier tasks.

## Remaining issues

None blocking. Everything requested for Task 002A is implemented and
passes every check runnable outside Docker. The "Local checks still
required" above are the only gaps, and all of them are inherent to not
having Docker/PostgreSQL in this execution environment rather than
anything left undone in the code itself.

## Recommended next step

Run the "Local checks still required" above against the real Docker
stack (`docker compose exec backend alembic upgrade head`, then
`python -m app.cli.create_admin`, then the example PowerShell requests
in `backend/README.md`) to confirm parity with the SQLite-based
validation done here. After that, the natural next backend task is
project management (project CRUD + membership), which can build
directly on `require_roles(...)` and the now-tested `get_current_user`
dependency without further changes to the auth layer. The frontend
still has no login UI — that remains open for a future task.
