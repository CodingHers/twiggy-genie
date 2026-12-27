import pytest

from twiggy_genie.genie.policy import PolicyRejection, validate_tool_call


def test_allowed_tools_validate_and_normalise():
    assert validate_tool_call("search_restaurants", {"city": "Pune"}) == {"city": "Pune"}
    assert validate_tool_call("get_menu", {"restaurant_id": "R001"}) == {
        "restaurant_id": "R001"
    }
    assert validate_tool_call("add_to_cart", {"dish_id": "D0001", "quantity": 2}) == {
        "dish_id": "D0001",
        "quantity": 2,
    }
    assert validate_tool_call("view_cart", {}) == {}
    assert validate_tool_call("preview_order", {}) == {}
    assert validate_tool_call("track_order", {"order_id": "x"}) == {"order_id": "x"}


def test_nones_are_dropped_for_optional_args():
    assert validate_tool_call(
        "search_restaurants", {"city": None, "cuisine": "Chinese"}
    ) == {"cuisine": "Chinese"}


def test_dec017_search_filters_validate_and_defaults_drop():
    args = {
        "city": "Bengaluru",
        "veg_only": True,
        "max_price_paise": 30000,
        "max_eta_minutes": 30,
    }
    assert validate_tool_call("search_restaurants", args) == args
    # Explicit default (veg_only False) is dropped like an unset optional.
    assert validate_tool_call("search_restaurants", {"veg_only": False}) == {}


@pytest.mark.parametrize(
    "name,args",
    [
        ("place_order", {"confirmation_id": "x"}),  # model may never place
        ("update_profile", {"diet": "veg"}),
        ("delete_cart", {}),
        ("add_to_cart", {"dish_id": "D0001", "quantity": 0}),
        ("add_to_cart", {"dish_id": "D0001", "quantity": 51}),
        ("add_to_cart", {"dish_id": "D0001"}),  # missing quantity
        ("add_to_cart", {"dish_id": "D0001", "quantity": 1, "user_id": "spoof"}),
        ("get_menu", {}),
        ("preview_order", {"max_total_paise": -5}),
        ("track_order", {"order_id": ""}),
        ("search_restaurants", {"price_band": 9}),
        ("search_restaurants", {"max_price_paise": 0}),
        ("search_restaurants", {"max_eta_minutes": -1}),
        ("search_restaurants", {"veg_only": "yes"}),
        ("view_cart", {"user_id": "spoof"}),
    ],
)
def test_disallowed_or_invalid_calls_rejected(name, args):
    with pytest.raises(PolicyRejection):
        validate_tool_call(name, args)


def test_non_dict_args_rejected():
    with pytest.raises(PolicyRejection):
        validate_tool_call("view_cart", "x")


def test_json_string_args_are_parsed_then_validated():
    # DEC-026: some providers emit tool args as a JSON string.
    assert validate_tool_call(
        "search_restaurants", '{"city": "Pune", "veg_only": true}'
    ) == {"city": "Pune", "veg_only": True}
    with pytest.raises(PolicyRejection):
        validate_tool_call("search_restaurants", '{"city": "Pune", "user_id": "x"}')
    with pytest.raises(PolicyRejection):
        validate_tool_call("search_restaurants", "not json")
    with pytest.raises(PolicyRejection):
        validate_tool_call("search_restaurants", '["Pune"]')
