import json
import os
from pathlib import Path

MIGRATIONS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


def select_database_url(environ: dict[str, str] | None = None) -> str:
    env = environ if environ is not None else os.environ
    url = (env.get("MIGRATION_DATABASE_URL") or env.get("DATABASE_URL") or "").strip()
    if not url:
        raise RuntimeError("MIGRATION_DATABASE_URL or DATABASE_URL must be set")
    return url


def apply_migrations(conn, migrations_dir: Path | str = "migrations") -> list[str]:
    base = Path(migrations_dir)
    sql_files = sorted(p for p in base.glob("*.sql") if p.is_file())

    with conn.cursor() as cur:
        cur.execute(MIGRATIONS_TABLE_SQL)
        cur.execute("SELECT version FROM schema_migrations ORDER BY version;")
        applied = {row[0] for row in cur.fetchall()}

    if hasattr(conn, "commit"):
        conn.commit()

    newly_applied: list[str] = []
    for path in sql_files:
        version = path.stem
        if version in applied:
            continue
        sql = path.read_text(encoding="utf-8")
        try:
            with conn.cursor() as cur:
                cur.execute(sql)
                cur.execute(
                    "INSERT INTO schema_migrations (version) VALUES (%s);",
                    (version,),
                )
            if hasattr(conn, "commit"):
                conn.commit()
            newly_applied.append(version)
        except Exception:
            if hasattr(conn, "rollback"):
                conn.rollback()
            raise

    return newly_applied


def main() -> None:
    import psycopg

    db_url = select_database_url()
    migrations_dir = Path(__file__).resolve().parent / "migrations"
    with psycopg.connect(db_url) as conn:
        applied = apply_migrations(conn, migrations_dir)
    print(json.dumps({"applied": applied}))


if __name__ == "__main__":
    main()
