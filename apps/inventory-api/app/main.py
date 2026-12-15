import os
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy import Integer, create_engine, select, text, update
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    pass


class InventoryItem(Base):
    __tablename__ = "inventory"

    product_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    available: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class ReservationInput(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=20)


def database_url() -> str:
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    password_file = os.getenv("PGPASSWORD_FILE")
    password = Path(password_file).read_text(encoding="utf-8").strip() if password_file else os.getenv("PGPASSWORD", "")
    if not password:
        raise RuntimeError("Set DATABASE_URL or provide PGPASSWORD/PGPASSWORD_FILE")
    return URL.create(
        "postgresql+psycopg",
        username=os.getenv("PGUSER", "shopapp"),
        password=password,
        host=os.getenv("PGHOST", "postgres"),
        port=int(os.getenv("PGPORT", "5432")),
        database=os.getenv("PGDATABASE", "shop"),
        query={"sslmode": os.getenv("PGSSLMODE", "disable")},
    ).render_as_string(hide_password=False)


engine = create_engine(database_url(), pool_pre_ping=True, pool_size=2, max_overflow=2)
app = FastAPI(title="Shop Inventory API", version="1.0.0")
Instrumentator().instrument(app).expose(app, include_in_schema=False)


@app.on_event("startup")
def initialize_database() -> None:
    for attempt in range(30):
        try:
            Base.metadata.create_all(engine)
            with Session(engine) as session:
                session.execute(
                    insert(InventoryItem)
                    .values([{"product_id": product_id, "available": 20} for product_id in range(1, 7)])
                    .on_conflict_do_nothing(index_elements=[InventoryItem.product_id])
                )
                session.commit()
            return
        except Exception:
            if attempt == 29:
                raise
            time.sleep(2)


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.get("/readyz")
def ready():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.get("/api/inventory/{product_id}")
def get_inventory(product_id: int):
    with Session(engine) as session:
        item = session.get(InventoryItem, product_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Inventory item not found")
        return {"product_id": item.product_id, "available": item.available}


@app.post("/api/inventory/reservations", status_code=201)
def reserve_inventory(payload: ReservationInput):
    with Session(engine) as session, session.begin():
        item = session.scalar(
            select(InventoryItem).where(InventoryItem.product_id == payload.product_id).with_for_update()
        )
        if item is None:
            raise HTTPException(status_code=404, detail="Inventory item not found")
        if item.available < payload.quantity:
            raise HTTPException(status_code=409, detail="Insufficient inventory")
        remaining = item.available - payload.quantity
        session.execute(
            update(InventoryItem)
            .where(InventoryItem.product_id == payload.product_id)
            .values(available=InventoryItem.available - payload.quantity)
        )
        return {"product_id": item.product_id, "reserved": payload.quantity, "available": remaining}
