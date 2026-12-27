"""PostgreSQL catalogue writes. The caller owns the transaction."""

from itertools import batched

from sqlalchemy import Table, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ingestion.records import DishRecord, RestaurantRecord
from app.models.catalog import (
    Allergen,
    City,
    Cuisine,
    Dish,
    DishAllergen,
    Restaurant,
    RestaurantHours,
)


def _add_labels(db: Session, table: Table, names: set[str]) -> None:
    if names:
        db.execute(
            insert(table).on_conflict_do_nothing(), [{"name": name} for name in sorted(names)]
        )


def _upsert(db: Session, table: Table, rows: list[dict], key: str) -> set[str]:
    """Return IDs of inserted/changed records. Leave unchanged timestamps alone."""
    changed = set()
    for batch in batched(rows, 500, strict=False):
        statement = insert(table).values(list(batch))
        columns = [name for name in batch[0] if name != key]
        updates = {name: statement.excluded[name] for name in columns}
        statement = statement.on_conflict_do_update(
            index_elements=[key],
            set_={**updates, "updated_at": func.now()},
            where=or_(*(table.c[name].is_distinct_from(value) for name, value in updates.items())),
        )
        changed.update(db.scalars(statement.returning(table.c[key])))
    return changed


def _sync_allergens(db: Session, dishes: dict[str, DishRecord]) -> set[str]:
    """Replace mappings only for submitted dishes whose declared allergen set changed."""
    current: dict[str, set[str]] = {}
    for dish_id, name in db.execute(
        select(DishAllergen.dish_id, DishAllergen.allergen_name).where(
            DishAllergen.dish_id.in_(dishes)
        )
    ):
        current.setdefault(dish_id, set()).add(name)
    changed = {
        dish.id for dish in dishes.values() if current.get(dish.id, set()) != set(dish.allergens)
    }
    if not changed:
        return changed
    db.execute(delete(DishAllergen.__table__).where(DishAllergen.dish_id.in_(changed)))
    rows = [
        {"dish_id": dish_id, "allergen_name": name}
        for dish_id in sorted(changed)
        for name in dishes[dish_id].allergens
    ]
    if rows:
        db.execute(insert(DishAllergen.__table__), rows)
    return changed


def write_catalogue(
    db: Session,
    restaurants: dict[str, RestaurantRecord],
    dishes: dict[str, DishRecord],
    source: str,
) -> tuple[int, int]:
    _add_labels(db, City.__table__, {r.city for r in restaurants.values()})
    _add_labels(db, Cuisine.__table__, {r.cuisine for r in restaurants.values()})
    _add_labels(db, Allergen.__table__, {name for d in dishes.values() for name in d.allergens})
    restaurant_rows = [
        {**r.model_dump(exclude={"opens_at", "closes_at"}), "source": source}
        for r in restaurants.values()
    ]
    hours = [
        {"restaurant_id": r.id, "opens_at": r.opens_at, "closes_at": r.closes_at}
        for r in restaurants.values()
    ]
    dish_rows = [
        {**d.model_dump(exclude={"allergens"}), "allergen_count": len(d.allergens)}
        for d in dishes.values()
    ]
    changed_restaurants = _upsert(db, Restaurant.__table__, restaurant_rows, "id")
    changed_restaurants |= _upsert(db, RestaurantHours.__table__, hours, "restaurant_id")
    changed_dishes = _upsert(db, Dish.__table__, dish_rows, "id")
    changed_dishes |= _sync_allergens(db, dishes)
    return len(changed_restaurants), len(changed_dishes)
