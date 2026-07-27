# Task 003A Result

## Status

COMPLETED

Backend project management built on top of the uploaded Task 002B
repository, inside this isolated Claude code-execution environment.
Nothing was recreated from zero. Project **members** were not
implemented — explicitly deferred to Task 003B per the task's own
scope, and per your instruction.

## Before writing any new code: verifying the uploaded repository

The uploaded `ai-project-quality-copilot-task-002b.zip` came with its
own `docs/ai/reports/TASK_002B_RESULT.md`, which disclosed that its
review environment lacked `pwdlib` and `redis`, used unspecified
"temporary test adapters" outside the repository to reach its "51
passed, 1 skipped" result, and that **Ruff and mypy were never run at
all**. Rather than build on top of an unverified claim, this session:

1. Installed the real dependencies (`pwdlib[argon2]`, `redis`, `pyjwt`,
   `email-validator`, etc. — no stubs) into a fresh virtual
   environment.
2. Re-ran the full suite: **51 passed, 1 skipped** — the same count,
   now genuinely verified against real dependencies.
3. Ran `ruff check` (clean) and `ruff format --check` for the first
   time on this code — **3 files needed reformatting**
   (`app/services/user_service.py`, `tests/test_auth_login.py`,
   `tests/test_users_rbac.py`). Applied `ruff format` and re-ran the
   suite to confirm the purely-cosmetic change caused no regression.
4. Ran `mypy app` for the first time on this code — clean, 0 issues.
5. Ran `alembic upgrade head` / `downgrade -1` / `upgrade head`
   against a temporary SQLite database — all three succeeded.

Only after all of the above passed did Task 003A implementation begin.
This is reflected in "Files modified" below: the 3 reformatted files
are formatting-only and predate any Task 003A logic.

## Files created

```
backend/app/models/project.py
backend/app/schemas/project.py
backend/app/repositories/project_repository.py
backend/app/services/project_service.py
backend/app/api/v1/projects.py
backend/migrations/versions/3e0dc49c04fe_create_projects.py
backend/tests/test_projects.py
docs/ai/reports/TASK_003A_RESULT.md
```

## Files modified

```
backend/app/db/base.py            (+ shared utcnow() helper — see "Deviations")
backend/app/models/user.py        (uses the new shared utcnow() instead of a local, private copy)
backend/app/models/__init__.py    (docstring update)
backend/app/repositories/__init__.py  (docstring update)
backend/app/services/__init__.py      (docstring update)
backend/app/api/v1/__init__.py    (+ projects router)
backend/migrations/env.py         (+ import app.models.project, for Base.metadata / future autogenerate)
backend/README.md                 (+ Project management endpoints section, migration, examples, deferred-features update)
README.md                         (+ Task 003A status and section, migration comment update)

backend/app/services/user_service.py   (reformatted only — see "verifying the uploaded repository" above; no logic change)
backend/tests/test_auth_login.py       (reformatted only; no logic change)
backend/tests/test_users_rbac.py       (reformatted only; no logic change)
```

No project members, document upload, document processing, quality
rules, quality analysis, embeddings, RAG, chatbot, semantic cache,
reports, audit-log business features, or frontend project pages were
touched.

## Database migration

`3e0dc49c04fe_create_projects.py` (`down_revision = "0e698d760a57"`,
the existing `create_users` migration) creates `projects`: UUID
primary key, `name`, nullable `description`, `status` (`VARCHAR` +
`CHECK IN ('draft','active','archived')`, mirroring how `users.role`
is stored — see "Deviations"), `owner_id` (`FOREIGN KEY -> users.id`,
named `fk_projects_owner_id_users`), `knowledge_base_version`
(`CHECK >= 1`), and timezone-aware `created_at`/`updated_at`. Indexes
on `owner_id` and `status`. `downgrade()` drops only the two indexes
and the table itself — `users` is untouched.

**Validated in this environment** against a temporary SQLite database
(Docker/PostgreSQL unavailable here):

```
alembic upgrade head      -> users, then projects created
alembic downgrade -1      -> projects dropped, users remains
alembic upgrade head      -> projects recreated
alembic downgrade base    -> both tables dropped
alembic upgrade head      -> both recreated cleanly
```

All five ran cleanly. Foreign key, both indexes, and both CHECK
constraints were confirmed present via direct schema inspection after
`upgrade head`.

## Endpoints implemented

| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/api/v1/projects` | Administrator or project manager | Caller becomes `owner_id`; `owner_id`/unknown fields → 422; `status=archived` on create → 422. |
| GET | `/api/v1/projects` | Any authenticated user | Administrator: all; project manager: owned only; others: empty list (200). `page`/`page_size`/`status`/`search`. |
| GET | `/api/v1/projects/{id}` | Any authenticated user | Administrator: any; owner: own; else 404 `PROJECT_NOT_FOUND`. |
| PATCH | `/api/v1/projects/{id}` | Any authenticated user | Partial update (`name`/`description`/`status`); empty body → 422; `owner_id`/`knowledge_base_version` → 422; `status=archived` → 422; archived project → 409 `PROJECT_ARCHIVED`. |
| DELETE | `/api/v1/projects/{id}` | Any authenticated user | Soft-archives; idempotent; 204; row never deleted. |

`/api/v1/auth/*`, `/api/v1/users/*`, and `/api/v1/health` (Tasks
001B/002A/002B) are unchanged.

## Transactions and concurrency

Per the task's own rule ("repository methods use `flush()` where
needed, not independent commits" / "service controls transaction
boundaries" / "prevent lost updates using row locking or optimistic
concurrency; document the chosen approach"):

- **`ProjectRepository`** methods only ever call `.flush()`, never
  `.commit()` — mirroring the pattern the uploaded 002B repository
  already used for `UserRepository`.
- **`project_service`** functions each wrap their work in
  `try/except Exception: db.rollback(); raise`, and are the only place
  that calls `db.commit()`.
- **Row locking (chosen approach)**: `update_project` and
  `archive_project` load the target row through
  `ProjectRepository.get_by_id_for_update`, which issues
  `SELECT ... FOR UPDATE` when the bound dialect is PostgreSQL (a
  no-op read on SQLite, which doesn't need it for single-threaded
  tests). A second concurrent request touching the *same* project
  blocks until the first transaction finishes, then reads the
  already-updated row — so two concurrent `PATCH`es (or a `PATCH` and
  a `DELETE`) against one project cannot silently overwrite each
  other. `create_project` only ever inserts a new row and
  `list_projects` is read-only, so neither needs this.
- This is a **per-row** lock, deliberately simpler than the
  **global** `pg_advisory_xact_lock` the uploaded repository uses for
  administrator mutations — there is no project-side equivalent of
  "the system must always have at least one active administrator," so
  no cross-row invariant needs a global lock here.

## Tests

**81 passed, 1 skipped** (the skip is the uploaded repository's
existing real-PostgreSQL concurrency test — unrelated to this task,
correctly skipped with no PostgreSQL available).

30 new tests in `tests/test_projects.py`, covering all 31 required
items (items 10–12 and 13/14, and 26–27, are each covered by one
test with multiple assertions where the task grouped several closely
related behaviors):

```
test_project_defaults                                  (item 1)
test_invalid_status_rejected                            (item 2)
test_administrator_can_create                           (item 3)
test_project_manager_can_create                         (item 4)
test_quality_manager_cannot_create                       (item 5)
test_project_member_cannot_create                        (item 6)
test_owner_comes_from_authenticated_user                 (item 7)
test_client_supplied_owner_rejected                      (item 8)
test_archived_create_rejected                            (item 9)
test_administrator_sees_all_projects                     (item 10)
test_project_manager_sees_only_owned_projects             (item 11)
test_other_roles_get_empty_lists                          (item 12)
test_search_works                                         (item 13)
test_status_filter_works                                  (item 14)
test_pagination_is_correct                                (item 15)
test_owner_can_read_own_project                            (item 16)
test_administrator_can_read_any_project                    (item 17)
test_other_user_receives_404_on_read                       (item 18)
test_owner_can_update_own_project                          (item 19)
test_administrator_can_update_any_project                  (item 20)
test_other_user_receives_404_on_update                     (item 21)
test_empty_update_rejected                                 (item 22)
test_owner_and_kb_version_cannot_be_changed                (item 23)
test_archived_project_cannot_be_updated                    (item 24)
test_patch_cannot_set_archived                             (item 25)
test_owner_can_archive                                      (item 26)
test_administrator_can_archive                               (item 27)
test_other_user_receives_404_on_archive                     (item 28)
test_archive_is_soft                                          (item 29)
test_archive_is_idempotent                                    (item 30)
```

Item 31 (existing auth, user-management, and health tests still pass)
is the rest of the suite: `test_health.py` (7), `test_auth_register.py`
(8), `test_auth_login.py` (7), `test_auth_me.py` (7),
`test_users_rbac.py` (16), `test_create_admin.py` (6),
`test_admin_concurrency_postgres.py` (1, skipped) — all present and
passing/skipped exactly as before this task.

All project tests run against the same isolated in-memory SQLite
database used by the existing suite (`db_session`/`make_user`
fixtures, unchanged) — no PostgreSQL or Redis required, and nothing in
the request path is mocked.

Two real, minor bugs were caught and fixed while writing these tests
(both in the *test code*, not the application):

- `response_model_exclude_none=True` (an existing, deliberate
  convention from Task 002A/002B) correctly omits `description` from
  the JSON body when it's `None` — an early version of
  `test_project_defaults` asserted `data["description"] is None`,
  which raised `KeyError` rather than failing the intended way. Fixed
  to `data.get("description") is None`.
- `project_id` taken from a JSON response is a `str`; passing it
  directly to `Session.get(Project, project_id)` raised
  `AttributeError: 'str' object has no attribute 'hex'` against the
  `Uuid` column type. Fixed by converting with `uuid.UUID(project_id)`
  before the two direct-DB-read tests that needed it.

## Commands executed

```
ruff check app tests
ruff format --check app tests
mypy app
pytest -v
alembic upgrade head
alembic downgrade -1
alembic upgrade head
alembic downgrade base
alembic upgrade head
pip-audit -r requirements.txt
```

## Test results

`ruff check app tests`: **0 issues.** `ruff format --check app tests`:
**51 files already formatted.** `mypy app`: **0 issues, 40 source
files.** `pytest -v`: **81 passed, 1 skipped.** `pip-audit -r requirements.txt`:
**no known vulnerabilities** (dependencies unchanged from Task 002B —
no new packages were needed for project management).

## Docker/PostgreSQL checks still required

Docker is not available in this execution environment (confirmed:
`docker` is not on `PATH`). Not run here:

- `docker compose config` / `docker compose build backend`
- `docker compose up -d db redis backend` against real PostgreSQL
- `docker compose exec backend alembic upgrade head` against real
  PostgreSQL — validated here only against SQLite. The migration uses
  only portable DDL (`Uuid`, `String`, `Text`, `Integer`,
  `ForeignKey`, `CheckConstraint`, plain indexes), so it is not
  expected to behave differently on Postgres, but this has not been
  executed there.
- The `SELECT ... FOR UPDATE` locking path in
  `get_by_id_for_update` only actually takes a lock on PostgreSQL (the
  dialect check is `if dialect.name == "postgresql"`); SQLite testing
  here exercises the code path but not genuine concurrent-transaction
  blocking. A real concurrency test (two simultaneous `PATCH`/`DELETE`
  requests against the same project, against real Postgres) would
  need to be written the way the uploaded repository's
  `test_admin_concurrency_postgres.py` already does for administrator
  mutations — not done here, since it wasn't part of this task's
  required test list, but worth adding in a follow-up if lost-update
  protection needs its own direct evidence beyond code review.
- End-to-end verification with the PowerShell examples in
  `backend/README.md` against the running stack.

## Deviations

- **Shared `utcnow()` helper extracted to `app/db/base.py`.** The
  uploaded `app/models/user.py` had a private, module-local `_utcnow()`.
  Rather than either duplicating it in `app/models/project.py` or
  reaching into another model's private helper, it was promoted to a
  small public function in `db/base.py` (the module every model
  already imports `Base` from) and `user.py` was updated to import it
  from there instead. Zero behavior change — verified by the full
  suite passing identically before and after. This is a
  `backend/**`-scoped touch-up, not a redesign.
- **`status` is `VARCHAR` + `CHECK`, not a native PostgreSQL `ENUM`**
  — the same choice already made for `users.role` in Task 002A, kept
  for the same two reasons: `Base.metadata.create_all()` (used by
  tests) then generates a matching constraint automatically, and
  `downgrade()` only has to drop one table, with no separate `DROP TYPE`.
  Also, like `role`, `ProjectStatus` uses `values_callable` so
  SQLAlchemy stores each member's lowercase `.value` — Task 002A's own
  report documents a real bug this exact pattern already caught once
  (SQLAlchemy's `Enum` type stores member *names* by default); the fix
  was applied to `Project.status` from the start rather than
  discovered again the same way.
- **`id`, `created_at`, `updated_at` use Python-side defaults**
  (`uuid.uuid4`, the shared `utcnow()`), matching `users` and one of
  the two options the task explicitly allowed ("database-generated
  ... or generate secure UUID4 values in Python consistently").
- **Row-level locking, not optimistic concurrency, was the chosen
  approach** for lost-update prevention (task explicitly allowed
  either). Chosen for consistency with the pattern the uploaded
  repository already established for administrator mutations, rather
  than introducing a second, different concurrency strategy
  (e.g. a version column) into the same codebase.
- **Archiving an already-archived project does not bump `updated_at`
  again.** The task says archiving "updates `updated_at`" and is
  "idempotent"; read literally together, a repeated archive call could
  either re-touch `updated_at` every time or only on the real
  transition. This implementation only updates `updated_at` on an
  actual `draft`/`active` → `archived` transition — repeat calls are a
  true no-op beyond the accessibility check, which seemed like the
  more defensible reading of "idempotent" (repeated calls have no
  additional effect, not just "don't error").
- **`description` can be explicitly cleared to `null`; `name` cannot.**
  Not spelled out by the task, which only says `PATCH` accepts
  `name`/`description`/`status`. `ProjectUpdateRequest` uses Pydantic's
  `model_fields_set` to distinguish "field omitted" (leave alone) from
  "field explicitly provided" — this is what makes an explicit
  `"description": null` clear it, while an *omitted* `name` is left
  untouched. An explicit `"name": null` is rejected (422), since
  `name` is `NOT NULL` at the database level and the alternative
  (silently ignoring a null `name`) seemed more likely to surprise a
  caller than an explicit rejection.

## Remaining issues

None blocking. Everything requested for Task 003A is implemented and
passes every check runnable outside Docker/PostgreSQL. The
"Docker/PostgreSQL checks still required" above are the only gaps, and
all of them are inherent to not having Docker in this execution
environment rather than anything left undone in the code itself.

## Recommended next step

Run the Docker/PostgreSQL checks above locally to confirm parity with
the SQLite-based validation done here, in particular
`docker compose exec backend alembic upgrade head` against real
Postgres and a manual check that the `owner_id` foreign key and both
`CHECK` constraints landed as expected
(`\d projects` in `psql`, or `docker compose exec backend psql -U postgres -d quality_copilot -c '\d projects'`).
After that, Task 003B (project members) can build directly on
`ProjectRepository`/`project_service`'s existing `_can_access` pattern
without further changes to the project layer itself.

## Result report path

`docs/ai/reports/TASK_003A_RESULT.md` (this file)
