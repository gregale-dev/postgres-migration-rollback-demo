from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import os
from typing import Protocol


@dataclass
class OrderRecord:
    id: int
    customer_email: str
    amount_cents: int
    status: str
    fulfillment_note: str | None
    created_at: str


class OrderStore(Protocol):
    def get_schema_versions(self) -> list[str]: ...
    def list_orders(self) -> list[dict]: ...
    def get_order(self, order_id: int) -> dict | None: ...
    def create_order(
        self,
        customer_email: str,
        amount_cents: int,
        fulfillment_note: str | None = None,
    ) -> dict: ...


class InMemoryOrderStore:
    """Local/test store so unit tests run without a Postgres container."""

    def __init__(self, schema_versions: list[str] | None = None) -> None:
        self._versions = list(
            schema_versions or ["001_create_orders", "002_add_fulfillment_note"]
        )
        self._next_id = 1
        self._orders: dict[int, OrderRecord] = {}

    def get_schema_versions(self) -> list[str]:
        return list(self._versions)

    def list_orders(self) -> list[dict]:
        return [asdict(o) for o in sorted(self._orders.values(), key=lambda x: x.id, reverse=True)]

    def get_order(self, order_id: int) -> dict | None:
        rec = self._orders.get(order_id)
        return asdict(rec) if rec else None

    def create_order(
        self,
        customer_email: str,
        amount_cents: int,
        fulfillment_note: str | None = None,
    ) -> dict:
        rec = OrderRecord(
            id=self._next_id,
            customer_email=customer_email,
            amount_cents=amount_cents,
            status="pending",
            fulfillment_note=fulfillment_note,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self._orders[self._next_id] = rec
        self._next_id += 1
        return asdict(rec)


class PostgresOrderStore:
    def __init__(self, database_url: str | None = None) -> None:
        self._database_url = database_url or os.environ.get("DATABASE_URL", "")
        if not self._database_url:
            raise RuntimeError("DATABASE_URL must be set")

    def _connect(self):
        import psycopg

        return psycopg.connect(self._database_url)

    def get_schema_versions(self) -> list[str]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT version FROM schema_migrations ORDER BY version;")
            return [row[0] for row in cur.fetchall()]

    def list_orders(self) -> list[dict]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, customer_email, amount_cents, status, fulfillment_note, created_at
                FROM orders
                ORDER BY id DESC
                LIMIT 100;
                """
            )
            return [
                {
                    "id": r[0],
                    "customer_email": r[1],
                    "amount_cents": r[2],
                    "status": r[3],
                    "fulfillment_note": r[4],
                    "created_at": r[5].isoformat(),
                }
                for r in cur.fetchall()
            ]

    def get_order(self, order_id: int) -> dict | None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, customer_email, amount_cents, status, fulfillment_note, created_at
                FROM orders
                WHERE id = %s;
                """,
                (order_id,),
            )
            r = cur.fetchone()
            if not r:
                return None
            return {
                "id": r[0],
                "customer_email": r[1],
                "amount_cents": r[2],
                "status": r[3],
                "fulfillment_note": r[4],
                "created_at": r[5].isoformat(),
            }

    def create_order(
        self,
        customer_email: str,
        amount_cents: int,
        fulfillment_note: str | None = None,
    ) -> dict:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO orders (customer_email, amount_cents, fulfillment_note)
                    VALUES (%s, %s, %s)
                    RETURNING id, customer_email, amount_cents, status, fulfillment_note, created_at;
                    """,
                    (customer_email, amount_cents, fulfillment_note),
                )
                r = cur.fetchone()
            conn.commit()
            return {
                "id": r[0],
                "customer_email": r[1],
                "amount_cents": r[2],
                "status": r[3],
                "fulfillment_note": r[4],
                "created_at": r[5].isoformat(),
            }
