import os
import time
from pathlib import Path
from decimal import Decimal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import Boolean, Integer, Numeric, String, create_engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    pass


class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(String(500), default="")
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    category: Mapped[str] = mapped_column(String(60), default="General")
    image: Mapped[str] = mapped_column(String(500), default="")
    in_stock: Mapped[bool] = mapped_column(Boolean, default=True)


class ProductInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=500)
    price: Decimal = Field(gt=0, le=100000)
    category: str = Field(default="General", max_length=60)
    image: str = Field(default="", max_length=500)
    in_stock: bool = True


def database_url() -> str:
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    password_file = os.getenv("PGPASSWORD_FILE")
    password = Path(password_file).read_text(encoding="utf-8").strip() if password_file else os.getenv("PGPASSWORD", "")
    if not password:
        raise RuntimeError("Set DATABASE_URL or provide PGPASSWORD/PGPASSWORD_FILE")
    host = os.getenv("PGHOST", "postgres")
    port = os.getenv("PGPORT", "5432")
    database = os.getenv("PGDATABASE", "shop")
    user = os.getenv("PGUSER", "shopapp")
    from sqlalchemy.engine import URL
    return URL.create("postgresql+psycopg", username=user, password=password, host=host, port=int(port), database=database,
                      query={"sslmode": os.getenv("PGSSLMODE", "disable")}).render_as_string(hide_password=False)


engine = create_engine(database_url(), pool_pre_ping=True, pool_size=2, max_overflow=2)
app = FastAPI(title="Shop Catalog API", version="1.0.0")
Instrumentator().instrument(app).expose(app, include_in_schema=False)
SEED = [
    ("Everyday Backpack", "Weather-resistant carry-all with a padded laptop sleeve.", 59.00, "Accessories", "🎒"),
    ("Studio Headphones", "Comfortable over-ear headphones for work and travel.", 89.00, "Electronics", "🎧"),
    ("Ceramic Pour-over Set", "A handmade dripper and matching coffee server.", 42.00, "Home", "☕"),
    ("Trail Running Shoes", "Lightweight grip and cushioning for weekend miles.", 112.00, "Outdoor", "👟"),
    ("Desk Lamp", "Warm dimmable light with a compact metal base.", 36.00, "Home", "💡"),
    ("Insulated Bottle", "Keeps drinks cold for a long day out.", 28.00, "Outdoor", "🧴"),
]


@app.on_event("startup")
def initialize_database() -> None:
    for attempt in range(30):
        try:
            Base.metadata.create_all(engine)
            with Session(engine) as session:
                session.execute(insert(Product).values([
                    {"name": n, "description": d, "price": p, "category": c, "image": i}
                    for n, d, p, c, i in SEED
                ]).on_conflict_do_nothing(index_elements=[Product.name]))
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
    from sqlalchemy import text
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.get("/api/catalog/products")
def list_products():
    with Session(engine) as session:
        return [serialize_product(product) for product in session.scalars(select(Product).order_by(Product.id))]


@app.get("/api/catalog/products/{product_id}")
def get_product(product_id: int):
    with Session(engine) as session:
        product = session.get(Product, product_id)
        if not product:
            raise HTTPException(status_code=404, detail="Product not found")
        return serialize_product(product)


@app.post("/api/catalog/products", status_code=201)
def create_product(item: ProductInput):
    with Session(engine) as session:
        product = Product(**item.model_dump())
        session.add(product)
        session.commit()
        session.refresh(product)
        return serialize_product(product)


def serialize_product(product: Product):
    return {"id": product.id, "name": product.name, "description": product.description,
            "price": float(product.price), "category": product.category, "image": product.image,
            "in_stock": product.in_stock}
