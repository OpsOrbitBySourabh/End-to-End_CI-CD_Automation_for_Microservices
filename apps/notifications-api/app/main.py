import os
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from prometheus_fastapi_instrumentator import Instrumentator
from sqlalchemy import Integer, String, create_engine, select, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    pass


class NotificationRequest(Base):
    __tablename__ = "notification_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="accepted")


class NotificationInput(BaseModel):
    order_id: int = Field(gt=0)
    event_type: str = Field(min_length=1, max_length=60)
    channel: str = Field(pattern="^(email|sms)$")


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
app = FastAPI(title="Shop Notifications API", version="1.0.0")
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


@app.post("/api/notifications", status_code=202)
def create_notification(payload: NotificationInput):
    with Session(engine) as session:
        request = NotificationRequest(**payload.model_dump())
        session.add(request)
        session.commit()
        session.refresh(request)
        return {
            "id": request.id,
            "order_id": request.order_id,
            "status": request.status,
            "delivery": "not-configured",
        }


@app.get("/api/notifications/{notification_id}")
def get_notification(notification_id: int):
    with Session(engine) as session:
        request = session.scalar(
            select(NotificationRequest).where(NotificationRequest.id == notification_id)
        )
        if request is None:
            raise HTTPException(status_code=404, detail="Notification request not found")
        return {
            "id": request.id,
            "order_id": request.order_id,
            "event_type": request.event_type,
            "channel": request.channel,
            "status": request.status,
        }
