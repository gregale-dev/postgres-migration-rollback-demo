import os
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.store import OrderStore, PostgresOrderStore


class CreateOrderRequest(BaseModel):
    customer_email: str = Field(min_length=3, max_length=254)
    amount_cents: int = Field(ge=0)
    fulfillment_note: str | None = Field(default=None, max_length=500)


def create_app(store: OrderStore | None = None) -> FastAPI:
    app = FastAPI(title="Gregale Postgres Migration & Rollback Demo")
    state: dict[str, OrderStore | None] = {"store": store}

    def get_store() -> OrderStore:
        if state["store"] is None:
            state["store"] = PostgresOrderStore(os.environ.get("DATABASE_URL"))
        return state["store"]

    @app.get("/healthz")
    def healthz():
        # Readiness probe stays independent of Postgres so idle DB suspension works cleanly.
        return {"ok": True}

    @app.get("/schema-version")
    def schema_version():
        versions = get_store().get_schema_versions()
        return {
            "latest": versions[-1] if versions else None,
            "applied": versions,
        }

    @app.get("/orders")
    def list_orders():
        orders = get_store().list_orders()
        return {"count": len(orders), "orders": orders}

    @app.post("/orders", status_code=201)
    def create_order(body: CreateOrderRequest):
        return get_store().create_order(
            customer_email=body.customer_email,
            amount_cents=body.amount_cents,
            fulfillment_note=body.fulfillment_note,
        )

    @app.get("/orders/{order_id}")
    def get_order(order_id: int):
        order = get_store().get_order(order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="order_not_found")
        return order

    return app


app = create_app()
