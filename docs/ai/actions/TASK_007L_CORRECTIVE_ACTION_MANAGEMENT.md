# Task 007L — Corrective Action Management

Task 007L turns Agent findings and recommendations into a controlled operational remediation workflow.
The goal is not to let the Agent silently modify a project: every imported or manually created action is
owned, dated, status-driven, auditable, and requires human validation before closure.

## Workflow

```text
Agent finding / proposal          Manual action
           \                         /
            \                       /
             v                     v
                  TO_VALIDATE
                       |
                    validate
                       v
                     OPEN
                       |
                     start
                       v
                  IN_PROGRESS <---- BLOCKED
                       |
            closure evidence required
                       v
                   COMPLETED
                       |
                  human verify
                       v
                    VERIFIED
```

Cancellation is allowed before completion. A completed action can be reopened when verification fails.
Every transition is persisted in `corrective_action_events`.

## Priority model

- `P1`: critical/high Agent recommendations or urgent corrective work.
- `P2`: important corrective work with material delivery impact.
- `P3`: standard follow-up and lower-severity remediation.

## Data model

`corrective_actions` stores:

- source lineage (`manual`, `agent_finding`, `agent_proposal`),
- source Agent run/finding/proposal ids,
- priority and workflow status,
- responsible user id and/or business owner label,
- due date and overdue state,
- expected result,
- expected closure evidence,
- dependencies,
- risk if not done,
- actual closure evidence,
- validation/completion/verification actors and timestamps.

`corrective_action_events` stores the immutable business audit trail.

## Agent import

`POST /projects/{project_id}/actions/import-agent` imports the latest completed Agent run, or an explicit
run id. Rejected Agent proposals are ignored. Approved proposals become `open`; pending proposals become
`to_validate`. The import is idempotent because one corrective action can be linked to a proposal only once.

Professional metadata already emitted by the Agent is preserved:

- recommended owner,
- recommended due delay,
- expected result,
- closure evidence requirement,
- dependencies,
- risk if not done.

## API

```text
GET   /api/v1/projects/{project_id}/actions
GET   /api/v1/projects/{project_id}/actions/dashboard
POST  /api/v1/projects/{project_id}/actions
POST  /api/v1/projects/{project_id}/actions/import-agent
GET   /api/v1/projects/{project_id}/actions/{action_id}
PATCH /api/v1/projects/{project_id}/actions/{action_id}
POST  /api/v1/projects/{project_id}/actions/{action_id}/transition
POST  /api/v1/projects/{project_id}/actions/{action_id}/evidence
GET   /api/v1/projects/{project_id}/actions/{action_id}/events
```

## UI

The new project tab **Actions** provides:

- KPI cards: actions awaiting validation, active P1, overdue, in progress, verified;
- Table view;
- Kanban view;
- Timeline view;
- priority/status/search filters;
- import from the latest Agent mission;
- manual action creation;
- action detail sheet;
- closure evidence entry;
- controlled status transitions;
- per-action audit history.

## Safety rules

1. Agent recommendations are never silently marked completed.
2. Imported pending proposals require human validation.
3. An action cannot move to `completed` without at least one actual closure-evidence item.
4. `verified` is a separate human verification step after completion.
5. Archived projects cannot be modified.
6. Source proposal import is idempotent.
