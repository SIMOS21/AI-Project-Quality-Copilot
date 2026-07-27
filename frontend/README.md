# AI Project Quality Copilot — Frontend

Professional Next.js App Router interface for the existing FastAPI backend.

## Routes

```text
/login
/register
/dashboard
/projects
/projects/[projectId]
/projects/[projectId]/documents
/projects/[projectId]/quality
/quality
/settings
```

## Configuration

Copy `.env.example` to `.env.local`:

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1
```

## Local validation

```powershell
npm ci
npm run lint
npm run type-check
npm run build
npm audit
```

Do not run `npm audit fix --force` automatically.

## Architecture

- `app/`: route layouts and pages
- `components/`: reusable layout, feature, and UI components
- `lib/api/`: centralized typed FastAPI client modules
- `lib/auth/`: isolated bearer-token persistence
- `hooks/`: reusable UI hooks
- `types/`: frontend domain contracts matching Pydantic schemas

The frontend never calculates the official quality score. It displays deterministic results returned by Task 004C.
