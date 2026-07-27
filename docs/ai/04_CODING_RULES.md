# Coding Rules

## General

- Keep each module focused on one responsibility.
- Do not add future features during the current task.
- Do not delete existing work unless the task explicitly requires it.
- Never commit secrets, `.env`, build output, virtual environments, dependency folders, or local volumes.
- Use descriptive names and explicit types.
- Avoid duplicated configuration.

## Python

- Target Python 3.11 or newer.
- Use type hints for public functions.
- Use Pydantic for configuration and API schemas.
- Keep routes thin.
- Use structured logging.
- Never expose internal exception details.
- Format and lint with Ruff.
- Test with pytest.

## TypeScript

- Enable strict mode.
- Avoid `any`.
- Keep API calls in a dedicated client module.
- Separate server and client components deliberately.
- Run lint, type checking, and production build.

## API

- Use `/api/v1`.
- Use the standard response envelope.
- Use proper HTTP status codes.
- Never expose stack traces, secrets, or server paths.

## Docker

- Use health checks where practical.
- Use named volumes.
- Document one-command startup.

## Tests

- Every implemented endpoint needs a success test.
- Important failure behavior must also be tested.
- A task is incomplete while required commands fail.

## Reporting

Every task must create a concise result report in `docs/ai/reports/`.
