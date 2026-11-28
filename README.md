# Postgres Migration & Coordinated Rollback Demo (FastAPI + Gregale)

[![Deploy on Gregale](https://gregale.dev/deploy-badge.svg)](https://gregale.dev/deploy?repo=https://github.com/gregale-dev/postgres-migration-rollback-demo)

A FastAPI + managed PostgreSQL starter showing how
[Gregale release migrations and database rollbacks](https://gregale.dev/features/database-rollbacks)
work together cleanly:

- **Pre-traffic release command:** `release.command: python migrate.py` runs
  with `MIGRATION_DATABASE_URL` before a new release takes traffic. A failed
  migration aborts the release before any request hits new code.
- **Role separation in `gregale.yaml`:** Only `migrate.py` receives
  `MIGRATION_DATABASE_URL` (`access: migration`); serving instances receive
  `DATABASE_URL` (`access: read_write`).
- **Coordinated code + database rollback (`--restore-databases`):** When a
  migration breaks assumptions or drops data, `gregale rollback <app> --to <vN> --restore-databases`
  restores managed Postgres to the exact start timestamp of the crossed release
  command into a **new** database (`<name>-before-v<revision>`), verifies SQL
  credentials, and cuts over atomically — leaving post-incident writes untouched
  in the original database.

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

## Coordinated rollback walkthrough

1. **Initial deploy (`v1`):**

```sh
gregale deploy --name rollback-demo --size small
```

2. **Ship a schema change:** Copy `migrations_demo/003_incompatible_drop_example.sql`
   into `migrations/` and deploy (`v2`).

3. **Roll back code and database together:**

```sh
gregale rollback rollback-demo --to v1 --restore-databases
```

Gregale restores `rollback-demo-db` to a new database (`rollback-demo-db-before-v2`)
at the start time of `v2`'s release command, rebinds `DATABASE_URL` /
`MIGRATION_DATABASE_URL`, verifies SQL connectivity, and switches traffic back
to `v1`.

4. **Data-only PITR restore (without changing code):**

```sh
gregale postgres restore rollback-demo-db \
  --name rollback-demo-db-0900 \
  --point-in-time 2026-11-26T09:00:00Z \
  --switch rollback-demo
```

## Guides

On [gregale.dev](https://gregale.dev):

- [Roll back a bad migration: code and database together](https://gregale.dev/articles/rollback-code-and-database)
- [Test a migration on a copy of production Postgres that deletes itself](https://gregale.dev/articles/test-migration-postgres-branch-ttl)
- [Host Django and Postgres with safe pre-traffic migrations and rollback](https://gregale.dev/articles/host-django-postgres-migrations-rollback)
- [PaaS release rollbacks and PostgreSQL migration recovery compared across 8 platforms](https://gregale.dev/research/paas-rollback-and-migration-recovery-matrix-2026-11-26)

## License

MIT — see [LICENSE](./LICENSE).
