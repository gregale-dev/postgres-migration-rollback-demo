"""Compare a schema repair with actual WAL replay in two disposable local clusters."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import mkdtemp
import time

import psycopg

from app.store import PostgresOrderStore
from migrate import apply_migrations

ROOT = Path(__file__).resolve().parent
MARKER = "before_drop"
PORT = 5432  # Part of the private Unix socket file name. TCP is disabled.


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def run(*args):
    subprocess.run(args, check=True, stdout=sys.stderr)


def configure(data, sockets, settings):
    sockets.mkdir(mode=0o700)
    with (data / "postgresql.conf").open("a") as cfg:
        cfg.write(f"""
listen_addresses = ''
unix_socket_directories = '{sockets}'
unix_socket_permissions = 0700
port = {PORT}
{settings}
""")


@contextmanager
def cluster(data, sockets):
    log = data.parent / (data.name + ".log")
    try:
        run("pg_ctl", "-D", data, "-l", log, "-w", "-t", "60", "start")
        dsn = psycopg.conninfo.make_conninfo(
            host=str(sockets),
            port=PORT,
            user="demo",
            dbname="postgres",
            connect_timeout=5,
        )
        with psycopg.connect(dsn) as conn:
            actual = conn.execute("SHOW data_directory").fetchone()[0]
            require(Path(actual).samefile(data), "Unexpected cluster")
        yield dsn
    except Exception:
        if log.exists():
            print(log.read_text()[-1500:], file=sys.stderr)
        raise
    finally:
        if (data / "postmaster.pid").exists():
            run("pg_ctl", "-D", data, "-w", "-m", "fast", "stop")


def snapshot(store):
    return [
        {"id": row["id"], "cents": row["amount_cents"], "note": row["fulfillment_note"]}
        for row in reversed(store.list_orders())
    ]


def experiment(work):
    source, copy = work / "source", work / "copy"
    archive = work / "archive"
    archive.mkdir(mode=0o700)
    run(
        "initdb",
        "-D",
        source,
        "-U",
        "demo",
        "--auth-local=trust",
        "--auth-host=reject",
        "--no-locale",
        "--encoding=UTF8",
    )
    configure(
        source,
        work / "one",
        f"""
wal_level = replica
archive_mode = on
archive_command = 'test ! -f {archive}/%f && cp %p {archive}/%f'
""",
    )
    with cluster(source, work / "one") as dsn:
        store = PostgresOrderStore(dsn)
        with psycopg.connect(dsn) as conn:
            version = conn.execute("SHOW server_version").fetchone()[0].split()[0]
            apply_migrations(conn, ROOT / "migrations")
        store.create_order("one@example.invalid", 1200, "front desk")
        backup = snapshot(store)
        run("pg_basebackup", "--dbname", dsn, "-D", copy, "-X", "stream", "-c", "fast")
        run("pg_verifybackup", copy)

        # This edit must come from WAL because it happened after the backup.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                "UPDATE orders SET fulfillment_note = 'side door' WHERE id = 1"
            )
            before = snapshot(store)
            conn.execute("SELECT pg_create_restore_point(%s)", (MARKER,))
        with psycopg.connect(dsn) as conn:
            apply_migrations(conn, ROOT / "migrations_demo")

        # Simulate a writer compatible with the new schema. The old reader needs the note.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO orders (customer_email, amount_cents) VALUES "
                "('two@example.invalid', 750)"
            )
            try:
                store.list_orders()
            except psycopg.errors.UndefinedColumn as exc:
                error = exc.sqlstate
            else:
                raise RuntimeError("The old orders query unexpectedly worked")
            conn.execute("ALTER TABLE orders ADD COLUMN fulfillment_note TEXT")
            repaired = snapshot(store)
            last = conn.execute("SELECT pg_walfile_name(pg_switch_wal())").fetchone()[0]
            deadline = time.monotonic() + 30
            while not (
                source / "pg_wal" / "archive_status" / (last + ".done")
            ).exists():
                require(time.monotonic() < deadline, "WAL archive timed out")
                time.sleep(0.2)

        configure(
            copy,
            work / "two",
            f"""
archive_mode = off
restore_command = 'cp {archive}/%f %p'
recovery_target_name = '{MARKER}'
recovery_target_action = 'promote'
""",
        )
        (copy / "recovery.signal").touch()
        with cluster(copy, work / "two") as restored:
            with psycopg.connect(restored, autocommit=True) as conn:
                deadline = time.monotonic() + 30
                while conn.execute("SELECT pg_is_in_recovery()").fetchone()[0]:
                    require(time.monotonic() < deadline, "Recovery timed out")
                    time.sleep(0.2)
            recovered = snapshot(PostgresOrderStore(restored))
            original = snapshot(store)
            require(
                backup == [{"id": 1, "cents": 1200, "note": "front desk"}], "Bad seed"
            )
            require(
                before == [{"id": 1, "cents": 1200, "note": "side door"}], "Bad update"
            )
            require(recovered == before, "Restore did not reach the correct point")
            require(
                original
                == repaired
                == [
                    {"id": 1, "cents": 1200, "note": None},
                    {"id": 2, "cents": 750, "note": None},
                ],
                "Original orders changed or a missing value unexpectedly returned",
            )
            return {
                "postgresql": version,
                "target": MARKER,
                "base_backup": backup,
                "before_migration": before,
                "old_query_sqlstate": error,
                "original_after_adding_column": original,
                "restored_copy": recovered,
            }


def main():
    # No existing server or supplied connection string can be selected.
    for key in list(os.environ):
        if key.startswith("PG") or key in {"DATABASE_URL", "MIGRATION_DATABASE_URL"}:
            del os.environ[key]
    for tool in ("initdb", "pg_ctl", "pg_basebackup", "pg_verifybackup", "pg_waldump"):
        require(
            shutil.which(tool),
            f"Add PostgreSQL server binaries to PATH (missing {tool})",
        )
    work = Path(mkdtemp(prefix="orders-", dir="/tmp"))
    try:
        result = experiment(work)
    finally:
        if any(work.glob("*/postmaster.pid")):
            print(f"Cluster may still be running. Inspect {work}", file=sys.stderr)
        else:
            shutil.rmtree(work)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
