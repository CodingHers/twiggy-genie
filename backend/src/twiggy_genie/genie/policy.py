"""Model tool-call policy: allowlist + strict argument validation.

The model is untrusted input. Only these seven tools may be proposed by
the model; ``place_order`` is deliberately absent (DEC-011: placement
only ever happens after explicit UI approval, via a fixed server-side
MCP call). Arguments must match the mirrored schemas exactly — unknown
fields (e.g. a spoofed user_id) are rejected before any execution.
"""

import json

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchRestaurantsArgs(_Strict):
    city: str | None = None
    cuisine: str | None = None
    min_rating: float | None = None
    price_band: int | None = Field(default=None, ge=1, le=4)
    # DEC-017 optional filters, mirrored from the MCP tool schema.
    veg_only: StrictBool = False
    max_price_paise: int | None = Field(default=None, gt=0)
    max_eta_minutes: int | None = Field(default=None, gt=0)


class GetMenuArgs(_Strict):
    restaurant_id: str = Field(min_length=1)


class AddToCartArgs(_Strict):
    dish_id: str = Field(min_length=1)
    quantity: int = Field(ge=1, le=50)


class ViewCartArgs(_Strict):
    pass


class PreviewOrderArgs(_Strict):
    max_total_paise: int | None = Field(default=None, gt=0)


class TrackOrderArgs(_Strict):
    order_id: str = Field(min_length=1)


class CancelOrderArgs(_Strict):
    order_id: str = Field(min_length=1)


ARG_MODELS: dict[str, type[BaseModel]] = {
    "search_restaurants": SearchRestaurantsArgs,
    "get_menu": GetMenuArgs,
    "add_to_cart": AddToCartArgs,
    "view_cart": ViewCartArgs,
    "preview_order": PreviewOrderArgs,
    "track_order": TrackOrderArgs,
    "cancel_order": CancelOrderArgs,
}

MODEL_ALLOWED_TOOLS = frozenset(ARG_MODELS)


class PolicyRejection(ValueError):
    """Raised when a proposed tool call must not execute."""


def validate_tool_call(name: str, args: object) -> dict:
    """Return validated arguments, or raise PolicyRejection."""
    if name not in MODEL_ALLOWED_TOOLS:
        raise PolicyRejection(f"tool {name!r} is not available to the model")
    if isinstance(args, str):
        # Some providers emit tool arguments as a JSON string (observed
        # live with flash-lite, DEC-026): parse strictly, then validate
        # exactly as if the model had sent an object.
        try:
            args = json.loads(args)
        except ValueError as exc:
            raise PolicyRejection(
                f"tool {name!r} arguments must be an object"
            ) from exc
    if not isinstance(args, dict):
        raise PolicyRejection(f"tool {name!r} arguments must be an object")
    try:
        validated = ARG_MODELS[name].model_validate(args)
    except ValidationError as exc:
        raise PolicyRejection(f"invalid arguments for {name!r}: {exc.errors()}") from exc
    # Drop unset optionals (None or schema defaults such as veg_only=False)
    # so downstream calls only carry what the model actually asked for.
    return validated.model_dump(exclude_none=True, exclude_defaults=True)
