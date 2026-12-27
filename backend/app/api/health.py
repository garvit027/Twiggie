from typing import Literal

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel

from app.db.engine import database_ready

router = APIRouter(prefix="/health", tags=["Health"])


class Health(BaseModel):
    status: Literal["ok", "ready", "unavailable"]


@router.get("")
async def liveness() -> Health:
    """Check the API process independently of its dependencies."""
    return Health(status="ok")


@router.get("/ready", responses={503: {"model": Health, "description": "Database unavailable"}})
def readiness(request: Request, response: Response) -> Health:
    """Verify that PostgreSQL accepts a query."""
    if database_ready(request.app.state.engine):
        return Health(status="ready")
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return Health(status="unavailable")
