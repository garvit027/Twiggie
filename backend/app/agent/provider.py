"""Structured planning contract. All operations go through the application controller."""

import json
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.commerce import Id


class AgentError(Exception):
    def __init__(self, code: str, message: str, *, usage: dict[str, int] | None = None):
        self.code = code
        self.usage = usage or {}
        super().__init__(message)


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    query: str = Field(default="", max_length=100, pattern=r"^[^\x00]*$")
    dish_id: Id | Literal[""] = ""
    replacement_id: Id | Literal[""] = ""
    quantity: int | None = Field(default=None, ge=1, le=99)
    position: int | None = Field(default=None, ge=1, le=5)
    allergens: list[str] = Field(default_factory=list, max_length=20)
    diet: Literal["", "veg", "jain", "eggetarian", "nonveg"] = ""
    budget: int | None = Field(default=None, ge=0, le=10**9)
    minutes: int | None = Field(default=None, ge=1, le=1440)
    spice: Literal["", "mild", "spicy", "milder"] = ""

    @field_validator("quantity", "position", "budget", "minutes", mode="before")
    @classmethod
    def whole_numbers(cls, value):
        # Numeric values may be encoded as 2.0. Never round, or coerce booleans.
        return int(value) if isinstance(value, float) and value.is_integer() else value


class Plan(BaseModel):
    name: str
    args: Arguments = Field(default_factory=Arguments)
    usage: dict[str, int] = Field(default_factory=dict)


class Provider(Protocol):
    name: str
    model: str | None
    requests: int

    @property
    def configured(self) -> bool: ...

    async def plan(self, message: str, context: dict) -> Plan | None: ...


class Local:
    """Delegate discovery to the bounded local parser without contacting a service."""

    name = "local"
    model = None
    requests = 0
    configured = True

    async def plan(self, message: str, context: dict) -> None:
        return None


FUNCTIONS = {
    "recommend_dishes": "Find food. Use one cuisine, dish or restaurant substring as query, "
    "or omit query for general suggestions. Put constraints in their own fields.",
    "search_restaurants": "Recommend restaurants by name or cuisine.",
    "get_menu": "Show the menu of a known restaurant using query as its ID.",
    "add_to_cart": "Add a dish by explicit ID, suggestion position or name query.",
    "update_cart_item": "Set absolute quantity or substitute with replacement_id or name query.",
    "remove_cart_item": "Remove a specific item. Use a name substring as query or an explicit ID.",
    "view_cart": "Show cart and current cost.",
    "preview_order": "Request checkout review only.",
    "track_order": "Track the user's order.",
    "cancel_order": "Request cancellation of a clearly specified order.",
    "clarify": "Ask for missing or ambiguous information. Include any explicit constraints.",
}
_FIELDS = {
    "recommend_dishes": ("query",),
    "search_restaurants": ("query",),
    "get_menu": ("query",),
    "add_to_cart": ("query", "dish_id", "position", "quantity"),
    "update_cart_item": ("query", "dish_id", "replacement_id", "position", "quantity"),
    "remove_cart_item": ("query", "dish_id"),
}
_CONSTRAINTS = ("diet", "budget", "minutes", "spice", "allergens")
_CONTEXT = {
    "limits",
    "city",
    "stage",
    "cuisine",
    "intent",
    "mentioned",
    "suggestions",
    "restaurants",
    "focus",
}


def fields_for(name: str):
    return _FIELDS.get(name, ()) + _CONSTRAINTS


def planning_input(message: str, context: dict) -> str:
    state = {k: v for k, v in context.items() if k in _CONTEXT}
    return json.dumps({"context": state, "user_message": message})


def checked_plan(name, args, usage):
    if name not in FUNCTIONS or not isinstance(args, dict) or args.keys() - set(fields_for(name)):
        raise ValueError
    return Plan(name=name, args=args, usage=usage)


PARAMETERS = {
    "query": {"type": "STRING"},
    "dish_id": {"type": "STRING"},
    "replacement_id": {"type": "STRING"},
    "quantity": {"type": "INTEGER", "minimum": 1, "maximum": 99},
    "position": {"type": "INTEGER", "minimum": 1, "maximum": 5},
    "diet": {"type": "STRING", "enum": ["veg", "jain", "eggetarian", "nonveg"]},
    "budget": {"type": "INTEGER", "minimum": 0},
    "minutes": {"type": "INTEGER", "minimum": 1, "maximum": 1440},
    "spice": {"type": "STRING", "enum": ["mild", "spicy", "milder"]},
    "allergens": {"type": "ARRAY", "items": {"type": "STRING"}},
}
