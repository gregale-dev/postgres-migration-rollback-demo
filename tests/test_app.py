from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from app.main import create_app
from app.store import InMemoryOrderStore
from migrate import apply_migrations, select_database_url


class FakeCursor:
    def __init__(self, state: dict):
        self._state = state
        self._rows: list[tuple] = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql: str, params=None):
        self._state["executed"].append((sql.strip(), params))
        normalized = sql.strip()
        if "SELECT version FROM schema_migrations" in normalized:
            self._rows = [(v,) for v in sorted(self._state["applied"])]
        elif normalized.startswith("INSERT INTO schema_migrations"):
            self._state["applied"].add(params[0])
            self._rows = []
        elif "FAIL_SQL" in normalized:
            raise RuntimeError("simulated migration syntax error")
        else:
            self._rows = []

    def fetchall(self):
        return list(self._rows)


class FakeConn:
    def __init__(self, initial_applied: set[str] | None = None):
        self.state = {
            "applied": set(initial_applied or set()),
            "executed": [],
            "commits": 0,
            "rollbacks": 0,
        }

    def cursor(self):
        return FakeCursor(self.state)

    def commit(self):
        self.state["commits"] += 1

    def rollback(self):
        self.state["rollbacks"] += 1


class MigrationAndApiTests(unittest.TestCase):
    def test_select_database_url_prefers_migration_credential(self):
        url = select_database_url(
            {
                "DATABASE_URL": "postgres://app:rw@db/app",
                "MIGRATION_DATABASE_URL": "postgres://migrator:admin@db/app",
            }
        )
        self.assertEqual(url, "postgres://migrator:admin@db/app")
        self.assertEqual(
            select_database_url({"DATABASE_URL": "postgres://local:dev@localhost/app"}),
            "postgres://local:dev@localhost/app",
        )

    def test_apply_migrations_orders_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            mdir = Path(tmp)
            (mdir / "002_second.sql").write_text("SELECT 2;", encoding="utf-8")
            (mdir / "001_first.sql").write_text("SELECT 1;", encoding="utf-8")

            conn = FakeConn()
            applied_first = apply_migrations(conn, mdir)
            self.assertEqual(applied_first, ["001_first", "002_second"])

            applied_second = apply_migrations(conn, mdir)
            self.assertEqual(applied_second, [])

    def test_apply_migrations_rolls_back_on_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            mdir = Path(tmp)
            (mdir / "001_bad.sql").write_text("FAIL_SQL;", encoding="utf-8")

            conn = FakeConn()
            with self.assertRaises(RuntimeError):
                apply_migrations(conn, mdir)
            self.assertEqual(conn.state["rollbacks"], 1)
            self.assertEqual(conn.state["applied"], set())

    def test_fastapi_orders_and_schema_endpoints(self):
        client = TestClient(create_app(store=InMemoryOrderStore()))

        health = client.get("/healthz")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"ok": True})

        schema = client.get("/schema-version")
        self.assertEqual(schema.status_code, 200)
        self.assertEqual(schema.json()["latest"], "002_add_fulfillment_note")

        created = client.post(
            "/orders",
            json={
                "customer_email": "ada@example.com",
                "amount_cents": 2500,
                "fulfillment_note": "leave at front desk",
            },
        )
        self.assertEqual(created.status_code, 201)
        order_id = created.json()["id"]

        listed = client.get("/orders")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["count"], 1)

        fetched = client.get(f"/orders/{order_id}")
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json()["customer_email"], "ada@example.com")

        missing = client.get("/orders/9999")
        self.assertEqual(missing.status_code, 404)
