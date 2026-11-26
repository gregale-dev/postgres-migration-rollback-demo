# Agent instructions

This project runs on Gregale (https://gregale.dev) with managed PostgreSQL,
`release.command` migrations, and coordinated code + database rollbacks.

## Overview
- Entrypoint: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Release migration: `python migrate.py` (uses `MIGRATION_DATABASE_URL`)
- Database config: `gregale.yaml` (`access: read_write` + `access: migration`)
- Tests: `pytest -q`

## Release & rollback workflow
1. Put `--non-interactive --json` before every `gregale` command.
2. Deploy with `gregale --non-interactive --json deploy --name <app>`.
   `migrate.py` runs before the new release takes traffic; if it exits non-zero,
   Gregale keeps the previous release serving.
3. Because the old code continues running while `migrate.py` executes and during
   canary rollout, keep normal migrations expand-only.
4. When a bad migration must be undone along with the release, ask the user
   before rolling back production, then run:
   `gregale --non-interactive --json rollback <app> --to <vN> --restore-databases`
   This creates a non-destructive `<db>-before-v<revision>` database and keeps
   recent writes intact in the original database.

More: https://gregale.dev/docs/releases and https://gregale.dev/docs/agents
