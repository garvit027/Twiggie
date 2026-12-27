"""Register all mappings before Alembic inspects Base.metadata."""

from app.models import catalog, domain, group
from app.models.base import Base

__all__ = ["Base", "catalog", "domain", "group"]
