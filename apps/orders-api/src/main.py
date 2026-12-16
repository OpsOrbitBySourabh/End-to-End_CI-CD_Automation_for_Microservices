import os
import time
from pathlib import Path
from decimal import Decimal

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import ForeignKey, Integer, Numeric, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    customer_email: Mapped[str] = mapped_column(String(254), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="accepted")
    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan", lazy="selectin")


class OrderItem(Base):
    __tablename__ = "order_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    product_id: Mapped[int] = mapped_column(Integer, nullable=False)
    product_name: Mapped[str] = mapped_column(String(120), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    order: Mapped[Order] = relationship(back_populates="items")


class RequestedItem(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=20)


class OrderInput(BaseModel):
    customer_name: str = Field(min_length=2, max_length=120)
    customer_email: str = Field(min_length=5, max_length=254)
    items: list[RequestedItem] = Field(min_length=1, max_length=20)


def database_url() -> str:
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    password_file = os.getenv("PGPASSWORD_FILE")
    password = Path(password_file).read_text(encoding="utf-8").strip() if password_file else os.getenv("PGPASSWORD", "")
    if not password:
        raise RuntimeError("Set DATABASE_URL or provide PGPASSWORD/PGPASSWORD_FILE")
    from sqlalchemy.engine import URL
    return URL.create("postgresql+psycopg", username=os.getenv("PGUSER", "shopapp"), password=password,
                      host=os.getenv("PGHOST", "postgres"), port=int(os.getenv("PGPORT", "5432")),
                      database=os.getenv("PGDATABASE", "shop"),
                      query={"sslmode": os.getenv("PGSSLMODE", "disable")}).render_as_string(hide_password=False)


engine = create_engine(database_url(), pool_pre_ping=True, pool_size=2, max_overflow=2)
app = FastAPI(title="Shop Orders API", version="1.0.0")
Instrumentator().instrument(app).expose(app, include_in_schema=False)
CATALOG_URL = os.getenv("CATALOG_URL", "http://catalog-api:8000")


@app.on_event("startup")
def initialize_database() -> None:
    for attempt in range(30):
        try:
            Base.metadata.create_all(engine)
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
    from sqlalchemy import text
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.post("/api/orders", status_code=201)
def create_order(payload: OrderInput):
    products = []
    try:
        with httpx.Client(timeout=5.0) as client:
            for requested in payload.items:
                response = client.get(f"{CATALOG_URL}/api/catalog/products/{requested.product_id}")
                if response.status_code == 404:
                    raise HTTPException(status_code=422, detail=f"Product {requested.product_id} does not exist")
                response.raise_for_status()
                product = response.json()
                if not product["in_stock"]:
                    raise HTTPException(status_code=409, detail=f"{product['name']} is out of stock")
                products.append((product, requested.quantity))
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Catalog is temporarily unavailable") from exc

    total = sum((Decimal(str(product["price"])) * quantity for product, quantity in products), Decimal("0.00"))
    with Session(engine) as session:
        order = Order(customer_name=payload.customer_name, customer_email=payload.customer_email, total=total)
        order.items = [OrderItem(product_id=p["id"], product_name=p["name"], quantity=q, unit_price=p["price"])
                       for p, q in products]
        session.add(order)
        session.commit()
        session.refresh(order)
        return serialize_order(order)


@app.get("/api/orders/{order_id}")
def get_order(order_id: int):
    with Session(engine) as session:
        order = session.scalar(select(Order).where(Order.id == order_id))
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")
        return serialize_order(order)


def serialize_order(order: Order):
    return {"id": order.id, "customer_name": order.customer_name, "customer_email": order.customer_email,
            "total": float(order.total), "status": order.status,
            "items": [{"product_id": i.product_id, "product_name": i.product_name, "quantity": i.quantity,
                       "unit_price": float(i.unit_price)} for i in order.items]}
