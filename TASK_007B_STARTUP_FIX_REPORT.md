# Task 007B — Full-stack startup fix

## Corrections retained

- `formatDateTime` is exported by `frontend/lib/formatters.ts`.
- The controlled agent performs hybrid retrieval with an OR-expanded risk query.

## Startup corrections

- `backend/.env` is no longer mandatory for Docker Compose startup.
- `JWT_SECRET_KEY` has an explicit local-development fallback and can be overridden from the root `.env`.
- PostgreSQL remains internal to Docker (`db:5432`) to avoid host-port conflicts.
- The backend applies `alembic upgrade head` automatically before starting Uvicorn.
- A fresh project can therefore be started with `docker compose up --build -d`.

## Recommended Windows command

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\start-dev.ps1
.\scripts\check-dev.ps1
```

## Validation performed

- Docker Compose YAML parsed with duplicate-key detection.
- All backend Python files compiled successfully before packaging.
- Alembic revision chain resolved to the single head `c8d4e6f1a205`.
- Frontend alias imports resolve to local files.
- `formatDateTime` export and hybrid-agent retrieval were verified in source.

The final Docker image build was not executed in the packaging environment because Docker is not installed there. The project is prepared for validation on Docker Desktop with the commands above.
