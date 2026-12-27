"""DEC-019 password hashing: OWASP-minimum Argon2id, verified offline."""

from argon2 import PasswordHasher

from twiggy_genie.auth.passwords import (
    hash_password,
    password_needs_rehash,
    verify_against_dummy,
    verify_password,
)


def test_hash_roundtrip_and_wrong_password():
    hashed = hash_password("correct horse battery staple")
    assert hashed.startswith("$argon2id$")
    assert verify_password(hashed, "correct horse battery staple") is True
    assert verify_password(hashed, "wrong password entirely") is False


def test_garbage_hash_verifies_false_not_exception():
    assert verify_password("not-a-real-hash", "whatever-12345") is False


def test_needs_rehash_detects_weaker_parameters():
    weak = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1)
    weak_hash = weak.hash("correct horse battery staple")
    assert password_needs_rehash(weak_hash) is True
    assert password_needs_rehash(hash_password("correct horse battery staple")) is False


def test_dummy_verify_never_raises():
    verify_against_dummy("any password at all")
