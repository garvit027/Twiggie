import base64
import hashlib
from datetime import timedelta
from enum import StrEnum
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.constraints import DIETS
from app.agent.provider import AgentError
from app.models.domain import Conversation, ConversationMessage, UserProfile, UserProfileAllergen


class Stage(StrEnum):
    DISCOVERING = "DISCOVERING"
    CART_EDITING = "CART_EDITING"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    AWAITING_HIGH_VALUE_CONFIRMATION = "AWAITING_HIGH_VALUE_CONFIRMATION"
    ORDER_PLACED = "ORDER_PLACED"


class Limits(BaseModel):
    diet: str
    allergens: list[str]
    budget: int | None
    minutes: int | None = None
    min_spice: int = 0
    max_spice: int = 5


class Choice(BaseModel):
    """A disambiguation question scoped to the cart that prompted it."""

    operation: str
    options: list[str]
    quantity: int
    cart_version: int | None
    replace: str | None = None


class State(BaseModel):
    limits: Limits
    city: str
    stage: Stage = Stage.DISCOVERING
    intent: str = "discover"
    cuisine: str | None = None
    choice: Choice | None = None
    questions: list[str] = Field(default_factory=list)
    mentioned: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    restaurants: list[str] = Field(default_factory=list)
    focus: str | None = None
    cart_id: str | None = None
    order_id: str | None = None
    pending: str | None = None
    usage: dict[str, int] = Field(default_factory=dict)


class Store:
    def __init__(self, engine, uid, turn, key):
        self.engine, self.uid, self.turn = engine, uid, turn
        self.cipher = Fernet(
            base64.urlsafe_b64encode(hashlib.sha256(("chat:" + key).encode()).digest())
        )

    def begin(self, cid: UUID | None, message: str):
        with Session(self.engine) as db, db.begin():
            profile = db.get(UserProfile, self.uid)
            if not profile:
                raise AgentError("UNAUTHORIZED", "Profile unavailable.")
            if cid:
                row = db.scalar(
                    select(Conversation)
                    .where(Conversation.id == cid, Conversation.user_id == self.uid)
                    .with_for_update()
                )
                if not row:
                    raise AgentError("NOT_FOUND", "Conversation unavailable.")
            else:
                row = Conversation(user_id=self.uid)
                db.add(row)
                db.flush()
            now = db.scalar(select(func.clock_timestamp()))
            if row.busy_until and row.busy_until > now:
                raise AgentError("BUSY", "Wait for the current turn to finish.")
            row.busy_until = now + timedelta(seconds=60)
            row.turn_id = self.turn
            labels = list(
                db.scalars(
                    select(UserProfileAllergen.allergen_name).where(
                        UserProfileAllergen.user_id == self.uid
                    )
                )
            )
            budget = profile.budget_paise // 100 if profile.budget_paise is not None else None
            state = (
                State.model_validate(row.state)
                if row.state
                else State(
                    city=profile.city,
                    limits=Limits(diet=profile.diet, allergens=labels, budget=budget),
                )
            )
            state.city = profile.city
            state.limits.diet = max(profile.diet, state.limits.diet, key=DIETS.index)
            state.limits.allergens = sorted(set(labels + state.limits.allergens))
            if budget is not None:
                state.limits.budget = min(
                    budget, state.limits.budget if state.limits.budget is not None else budget
                )
            db.add(ConversationMessage(conversation_id=row.id, role="user", content=message))
            # Consume the pending handoff before external I/O. Crashes fail closed.
            row.state = state.model_dump(mode="json") | {"pending": None}
            return row.id, state

    def finish(self, cid, state, reply):
        with Session(self.engine) as db, db.begin():
            row = db.get(Conversation, cid, with_for_update=True)
            if row.turn_id != self.turn or row.user_id != self.uid:
                raise AgentError("STALE", "Refresh the conversation.")
            row.turn_id = row.busy_until = None
            row.state = state.model_dump(mode="json")
            db.add(ConversationMessage(conversation_id=cid, role="assistant", content=reply))

    def seal(self, value: str):
        return self.cipher.encrypt(value.encode()).decode()

    def open(self, value: str):
        try:
            return self.cipher.decrypt(value.encode(), ttl=300).decode()
        except InvalidToken:
            raise AgentError("EXPIRED", "Request a fresh checkout preview.") from None
