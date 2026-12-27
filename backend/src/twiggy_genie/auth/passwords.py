"""Argon2id password hashing (DEC-019).

Parameters are the OWASP Password Storage Cheat Sheet minimum for
Argon2id (m=19 MiB, t=2, p=1), passed explicitly so library default
changes cannot silently weaken stored hashes. Verified against
argon2-cffi 25.1.0 installed-package behaviour 2026-12-27.
"""

import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from argon2.low_level import Type

_HASHER = PasswordHasher(
    time_cost=2,
    memory_cost=19456,  # KiB = 19 MiB
    parallelism=1,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

# Timing equalisation: login for an unknown email verifies against this
# dummy hash so response timing does not reveal registered emails.
_DUMMY_HASH = _HASHER.hash(secrets.token_urlsafe(32))


def hash_password(password: str) -> str:
    return _HASHER.hash(password)


def verify_password(hashed: str, password: str) -> bool:
    try:
        return bool(_HASHER.verify(hashed, password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_against_dummy(password: str) -> None:
    try:
        _HASHER.verify(_DUMMY_HASH, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        pass


def password_needs_rehash(hashed: str) -> bool:
    try:
        return bool(_HASHER.check_needs_rehash(hashed))
    except InvalidHashError:
        return False
