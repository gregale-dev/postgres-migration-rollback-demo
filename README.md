# Postgres Migration & Coordinated Rollback Demo (FastAPI + Gregale)

[![Deploy on Gregale](https://gregale.dev/deploy-badge.svg)](https://gregale.dev/deploy?repo=https://github.com/gregale-dev/postgres-migration-rollback-demo)

A FastAPI + managed PostgreSQL starter showing how
[Gregale release migrations and database rollbacks](https://gregale.dev/features/database-rollbacks)
work together. [Run the local recovery experiment](#where-do-later-orders-go-after-a-restore) to compare the actual rows.

- **Pre-traffic release command:** `release.command: python migrate.py` runs
  with `MIGRATION_DATABASE_URL` before a new release takes traffic. A failed
  migration stops the release. Earlier commits can still affect the old code.
- **Role separation in `gregale.yaml`:** Only `migrate.py` receives
  `MIGRATION_DATABASE_URL` (`access: migration`); serving instances receive
  `DATABASE_URL` (`access: read_write`).
- **Coordinated code + database rollback (`--restore-databases`):** When a
  migration breaks assumptions or drops data, `gregale rollback <app> --to <vN> --restore-databases`
  restores managed Postgres to the start of the earliest release command
  being undone. It creates a **new** database (`<name>-before-v<revision>`), verifies SQL
  credentials, and cuts over atomically — leaving post-incident writes untouched
  in the original database.

## Where do later orders go after a restore?

A point-in-time restore recovered the last edit to order 1. Order 2 arrived
after the restore point, so only the original database contained it.
Adding the column back made both rows readable but left the notes empty.

| State | Order 1 note | Order 2 |
| --- | --- | --- |
| Base backup | `front desk` | Absent |
| Restore point, after the edit | `side door` | Absent |
| Original after dropping and re-adding the column | `NULL` | Present, 750 cents |
| Restored copy | `side door` | Absent |

These are [recorded results](recovery-result.json) from two temporary local
PostgreSQL 16.15 clusters on December 14, 2026. This checks PostgreSQL
recovery and the starter's order query. It does not measure a Gregale
traffic switch, downtime or recovery speed.

### Reproduce the result

Run as a regular user on macOS or Linux. Put PostgreSQL 16 server tools
on `PATH`, including `initdb`, `pg_ctl`, `pg_basebackup`, `pg_verifybackup`
and `pg_waldump`. On macOS with Homebrew, use
`export PATH="$(brew --prefix postgresql@16)/bin:$PATH"`. From the repository root run

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python recovery_demo.py
```

[The script](recovery_demo.py) creates two private Unix socket directories
under a fresh temporary directory. It ignores existing database connection
settings and opens no TCP port. It stops and removes the temporary clusters
on normal completion. No Gregale account is required.

1. Apply the starter migrations and insert a synthetic order. Take a physical
   backup with `pg_basebackup` and verify it with `pg_verifybackup`.
2. Change the note to `side door` **after** the backup. Record a named
   restore point in the write-ahead log (WAL) before migration 003.
3. Run the example that drops the column. Insert a second order using SQL
   compatible with the new schema. The old application's query fails
   with SQLSTATE `42703` (undefined column).
4. Add the column back and read both orders. Restore the backup into a
   separate cluster and replay WAL to the named point. Read both databases
   with the original application query. The script exits with an error if
   the results differ from the table.

The edited note proves that recovery replayed changes made after the backup.
The [PostgreSQL recovery documentation](https://www.postgresql.org/docs/16/continuous-archiving.html)
explains why the archive matters. Before switching real traffic, decide how
to reconcile subsequent writes and dependent records. This example leaves
the later order in the original and never replays it into the copy.

## Run locally

Without Docker (runs fast unit & API route tests with `InMemoryOrderStore`):

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
```

With a local Postgres container:

```sh
docker run -d --name rollback-db -e POSTGRES_PASSWORD=dev -p 5432:5432 postgres:17
export DATABASE_URL=postgresql://postgres:dev@localhost:5432/postgres
python migrate.py
uvicorn app.main:app --reload
```

## How this maps to managed PostgreSQL on Gregale

A plain application rollback keeps the current database. For an eligible
release, `--restore-databases` also restores the database attached with
`access: migration`. Gregale uses the start of the earliest release command
being undone. The local experiment uses a named WAL marker instead.

For example, if v2 replaced v1, review both revisions and the restore
point before deciding whether to proceed. Replace the slug and revision
numbers with your own. The first command only inspects the changes.

```sh
gregale release diff v2 --against v1 --app my-api --rollback-impact --restore-impact
```

Check that the target build is retained, that exactly one migration database
is involved, that the point is inside the seven-day restore window and that
there is room for a permanent copy. Plan how to reconcile writes made
after the restore point, including new orders during copy preparation.
The switch briefly interrupts service. When ready, review the interactive
confirmation for the actual switch.

```sh
gregale rollback my-api --to v1 --expected-current v2 --restore-databases
```

Verify the serving version and read a known order after the switch. Keep
the original until the later writes have been reconciled. The temporary
extra restore slot cannot be used for this coordinated switch. See
[rollback prerequisites](https://gregale.dev/docs/rollback-with-database)
and [restore limits](https://gregale.dev/docs/postgres-point-in-time-restore#the-copy-and-your-plans-database-limit).

The included `gregale.yaml` uses the fixed database name `rollback-demo-db`.
Use an isolated workspace and change both database references to a fresh
name for any hosted experiment. Keep the destructive example in
`migrations_demo/` out of your normal deployment.

## Guides

On [gregale.dev](https://gregale.dev):

- [Compare a column repair with PostgreSQL point-in-time recovery](https://gregale.dev/articles/rollback-code-and-database#what-happens-to-orders-after-a-postgresql-restore)
- [Test a migration on a copy of production Postgres that deletes itself](https://gregale.dev/articles/test-migration-postgres-branch-ttl)
- [Host Django and Postgres with safe pre-traffic migrations and rollback](https://gregale.dev/articles/host-django-postgres-migrations-rollback)
- [PaaS release rollbacks and PostgreSQL migration recovery compared across 8 platforms](https://gregale.dev/research/paas-rollback-and-migration-recovery-matrix-2026-11-26)

## License

MIT — see [LICENSE](./LICENSE).
