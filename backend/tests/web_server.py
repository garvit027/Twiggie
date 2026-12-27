"""Playwright-only HTTP server. Real backend, disposable PostgreSQL schema, synthetic menu."""

from contextlib import asynccontextmanager
from datetime import datetime, time
from unittest.mock import patch
from uuid import uuid4

import uvicorn
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.config import Settings
from app.main import create_app
from app.models import Base
from app.models.catalog import City, Cuisine, Dish, Restaurant, RestaurantHours
from app.services.preferences import IST

HOST = "127.0.0.1"
PORT = 18000


def seed(db: Session):
    db.add_all([City(name="Bengaluru"), Cuisine(name="North Indian"), Cuisine(name="South Indian")])
    db.flush()
    for rid, name, cuisine in [
        ("R001", "Test Kitchen", "North Indian"),
        ("R002", "Test Tiffin", "South Indian"),
    ]:
        db.add(
            Restaurant(
                id=rid,
                source="fixture",
                name=name,
                city="Bengaluru",
                cuisine=cuisine,
                description="Synthetic Playwright restaurant",
                lat=12,
                lng=77,
                rating=4.7,
                is_open=True,
                price_band=1,
            )
        )
        db.flush()
        db.add(RestaurantHours(restaurant_id=rid, opens_at=time(8), closes_at=time(22)))
    for did, rid, name, price, rating, spice in [
        ("D0001", "R001", "Rajma Rice", 210, 4.9, 3),
        ("D0002", "R001", "Chana Masala", 290, 4.6, 4),
        ("D0003", "R001", "Jeera Rice", 175, 4.2, 1),
        ("D0004", "R002", "Masala Dosa", 180, 4.4, 2),
    ]:
        db.add(
            Dish(
                id=did,
                restaurant_id=rid,
                name=name,
                veg_type="veg",
                jain_friendly=did == "D0003",
                spice_level=spice,
                price_paise=price * 100,
                prep_minutes=10,
                rating=rating,
                allergen_count=0,
            )
        )


def main():
    # Explicit overrides prevent accidental use of a developer's provider or signing credentials.
    settings = Settings(
        ai_provider="local",
        jwt_secret=None,
        genie_mcp_url=f"http://{HOST}:{PORT}/mcp",
        simulator_step_seconds=4,
    )
    url = settings.database_url
    if url is None:
        raise RuntimeError("Set POSTGRES_PASSWORD before running Playwright.")
    app = create_app(settings)
    lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def isolated_lifespan(application):
        schema = "playwright_" + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as conn:
            conn.execute(CreateSchema(schema))
        isolated = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
        try:
            with isolated.begin() as conn:
                if conn.scalar(text("SELECT current_schema()")) != schema:
                    raise RuntimeError("The disposable Playwright schema is unavailable.")
                Base.metadata.create_all(conn)
            with Session(isolated) as db, db.begin():
                seed(db)
            # Keep kitchen hours reproducible across time zones and CI runs.
            with (
                patch("app.main.create_app_engine", return_value=isolated),
                patch(
                    "app.services.preferences.local_now",
                    side_effect=lambda: datetime.now(IST).replace(hour=13),
                ),
            ):
                async with lifespan(application):
                    yield
        finally:
            isolated.dispose()
            with admin.begin() as conn:
                conn.execute(DropSchema(schema, cascade=True))
            admin.dispose()

    app.router.lifespan_context = isolated_lifespan
    uvicorn.run(app, host=HOST, port=PORT, ws="none", log_level="warning")


if __name__ == "__main__":
    main()
