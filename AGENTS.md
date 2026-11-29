# Project Guidelines

## Project Goal

Build the P0 scope of the student grade warning system defined by the local PRD: data import, cutoff-time feature snapshots, model training, risk prediction, teacher interventions, follow-up evaluation, and reports.

## Source of Truth

- Use the root `task_plan.md` as the authoritative phase tracker when it exists.
- Update `task_plan.md` before handing off any completed phase.
- Keep the PRD, function diagrams, Figma references, and planning documents local.
- Do not commit PRD, prototype images, `.planning/`, or `task_plan.md` to GitHub.
- Only application code, database migrations, tests, and required repository configuration belong in GitHub.

## Technology

- Python 3.12
- Django 5.2
- SQLite for the local demonstration environment
- Django Templates and Bootstrap for server-rendered pages
- pandas, NumPy, scikit-learn, XGBoost, joblib, and SHAP for later ML phases

## Repository Layout

- `config/`: Django settings and root URL configuration
- `accounts/`: authentication and teacher/admin profiles
- `academics/`: students, terms, courses, offerings, and enrollments
- `data_imports/`: CSV batches, validation, and import history
- `features/`: cutoff-time feature snapshots
- `models/`: model training, artifacts, and activation
- `warning_center/`: prediction and warning workflows (app label: `warnings`)
- `interventions/`: intervention cases and updates
- `followups/`: final grades and prediction evaluation
- `reports/`: dashboards and exports

Do not create a Python application package named `warnings`; it conflicts with the standard library.

## Required Workflow

### Test-First Development

- For each feature or bug fix, write a failing test before production code.
- Run the focused test and confirm it fails for the expected reason.
- Implement the smallest change that makes the test pass.
- Run the complete test suite after the focused test passes.
- Keep test-only files in test utilities, not production modules.

Required verification:

```bash
.venv/bin/python manage.py test
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
```

Do not claim completion without fresh command output.

### Django Data Changes

- Add or update migrations for every model or constraint change.
- Use server-side permissions for every teacher-scoped query.
- Keep business history append-only where required by the PRD.
- Use stable error codes for import and workflow failures.
- Use transactions for batch writes and filesystem operations that can leave partial state.

## Data Invariants

- The default prediction cutoff is the end of week 8.
- Process features must be produced at or before `cutoff_at`.
- Final grades, makeup grades, final levels, and sensitive demographic fields must never enter process features.
- Historical outcomes and current follow-up results are labels only.
- `student_no + course_offering_id` identifies one enrollment.
- Repeated files of the same import type and SHA-256 must not create duplicate batches.
- Missing data must not be silently converted to zero or treated as low risk.

## UI and Figma

- The local Figma exports and HTML prototype are the visual baseline for the page-development phase.
- Preserve the layout hierarchy, spacing, typography, tables, cards, and interaction states shown in the prototype.
- Use Chinese UI text and PC-first responsive layouts.
- Risk levels must always combine text with color.
- Data-insufficient is a separate state and must not be shown as low risk.
- Every visible action must have a real server-side behavior or be clearly disabled.

## Security

- Never commit `.env`, credentials, tokens, model files, uploaded CSV files, or databases.
- Do not copy global Codex credentials into project configuration.
- Do not expose protected object existence through 403/404 differences.
- Validate file type, size, encoding, headers, and row-level values on the server.
- Escape user-controlled content through Django templates.

## Git

- Use branches prefixed with `codex/`.
- Keep commits focused and include tests with the behavior they verify.
- Do not commit local planning or requirement files.
- Do not use destructive Git commands without explicit user approval.
- The native Git HTTPS path is unreliable in this environment; use an approved API workaround when necessary.

## Delegation

- Do not spawn a subagent unless the user or applicable project instructions explicitly request it.
- If a subagent is authorized, use `deepseek-flash` with high reasoning effort.
- Authorized subagents must not spawn their own subagents.
- If those delegation constraints cannot be met, stop instead of continuing.

## Excluded Scope

- No student or parent portal.
- No real academic-system integration in V1.
- No automatic grade changes or disciplinary actions.
- No stress, concurrency, or P95 performance tests.
- No causal claims for model explanations or intervention effects.
