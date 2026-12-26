from twiggy_genie.simulator.state_machine import (
    TRANSITIONS,
    delay_after,
    is_terminal,
    next_status,
)

DELAYS = {"PLACED": 30, "ACCEPTED": 60, "PREPARING": 90, "OUT_FOR_DELIVERY": 120}


def test_full_chain_one_step_at_a_time():
    assert next_status("PLACED") == "ACCEPTED"
    assert next_status("ACCEPTED") == "PREPARING"
    assert next_status("PREPARING") == "OUT_FOR_DELIVERY"
    assert next_status("OUT_FOR_DELIVERY") == "DELIVERED"


def test_terminal_and_unknown_have_no_successor():
    assert next_status("DELIVERED") is None
    assert next_status("CANCELLED") is None
    assert next_status("BOGUS") is None
    assert is_terminal("DELIVERED") and is_terminal("CANCELLED")
    assert not is_terminal("PLACED")


def test_no_transition_skips_a_state():
    # every successor is exactly the next lifecycle state, never a jump
    expected = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    walked = ["PLACED"]
    while (nxt := next_status(walked[-1])) is not None:
        walked.append(nxt)
    assert walked == expected
    assert TRANSITIONS["PLACED"] == "ACCEPTED"


def test_delays_keyed_by_status_left():
    assert delay_after("PLACED", DELAYS) == 30
    assert delay_after("OUT_FOR_DELIVERY", DELAYS) == 120
    assert delay_after("DELIVERED", DELAYS) is None
    assert delay_after("CANCELLED", DELAYS) is None
