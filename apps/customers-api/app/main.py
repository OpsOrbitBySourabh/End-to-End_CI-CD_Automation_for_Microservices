import os
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import Integer, String, create_engine, select, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    pass


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)


class CustomerInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=254)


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
app = FastAPI(title="Shop Customers API", version="1.0.0")
Instrumentator().instrument(app).expose(app, include_in_schema=False)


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
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.post("/api/customers", status_code=201)
def create_customer(payload: CustomerInput):
    with Session(engine) as session:
        if session.scalar(select(Customer).where(Customer.email == payload.email)):
            raise HTTPException(status_code=409, detail="Customer already exists")
        customer = Customer(**payload.model_dump())
        session.add(customer)
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise HTTPException(status_code=409, detail="Customer already exists") from exc
        session.refresh(customer)
        return {"id": customer.id, "name": customer.name, "email": customer.email}


@app.get("/api/customers/{customer_id}")
def get_customer(customer_id: int):
    with Session(engine) as session:
        customer = session.get(Customer, customer_id)
        if customer is None:
            raise HTTPException(status_code=404, detail="Customer not found")
        return {"id": customer.id, "name": customer.name, "email": customer.email}
