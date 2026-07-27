# Git Workflow

## Branches

- `main`: stable only
- `develop`: integrated development
- `claude/task-001-foundation`: Task 001
- Future Claude branches: `claude/task-XXX-description`
- Future GPT branches: `gpt/task-XXX-review-or-engine`

## Rules

1. One task per branch.
2. Do not mix unrelated changes.
3. Run required checks before commit.
4. Use clear commits.
5. Merge into `develop` only after GPT-5.6 review.
6. Do not force-push shared branches.
7. Do not commit `.env`, secrets, node_modules, virtual environments, build output, or local volumes.

## Suggested Task 001 commits

```text
chore: initialize monorepo structure
feat: add backend health service
feat: add frontend starter interface
chore: add docker development stack
test: add foundation health checks
docs: add local setup instructions
```
