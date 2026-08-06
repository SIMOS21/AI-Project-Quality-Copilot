# Task 007D.1 — Frontend production build hotfix

## Context

The Task 007D Docker frontend build compiled the Next.js application but failed
during TypeScript validation because `AttachmentSecurityBadge` passed a native
`title` attribute to the shared `Badge` component while `Badge` exposed only a
restricted custom prop type.

The same build also reported two non-blocking `react-hooks/exhaustive-deps`
warnings caused by fallback arrays recreated on each render.

## Corrections

### Shared Badge typing

`frontend/components/ui/badge.tsx` now extends the native
`HTMLAttributes<HTMLSpanElement>` contract. The component therefore supports
standard safe span attributes such as `title`, `id`, `role`, `data-*` and
`aria-*`, while preserving the existing `tone`, `dot`, `children` and
`className` API.

The native attributes are forwarded to the rendered `<span>`.

### Stable hook dependencies

The following fallback arrays are now memoized:

- Chat conversation messages;
- Search response results.

This removes the two warnings reported by the production build without disabling
ESLint rules.

## Modified files

- `frontend/components/ui/badge.tsx`
- `frontend/app/(app)/projects/[projectId]/chat/page.tsx`
- `frontend/app/(app)/projects/[projectId]/search/page.tsx`
- `README.md`

## Database and API

No backend endpoint, database model or migration was changed.

Alembic head remains:

```text
d9e7f4a2b610
```

## Validation performed

- TypeScript/TSX syntax transpilation: 61 files passed.
- Targeted TypeScript regression check for `<Badge title="...">`: passed.
- The two unstable fallback expressions reported by ESLint are no longer present.
- Python compilation: passed.
- Static Alembic head check: `d9e7f4a2b610`.
- ZIP integrity and SHA-256: verified during packaging.

A complete `npm ci` / Next.js production build could not be run in the packaging
environment because its internal npm mirror returned HTTP 404 for dependency
tarballs. The real Docker build must therefore be rerun on the target PC.
