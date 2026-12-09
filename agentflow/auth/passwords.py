"""Password hashing with argon2id, and strength validation.

argon2id is the OWASP first choice for new applications. The library's
defaults are deliberately not overridden: they are tuned by people who track
hardware, and lowering them to speed up tests would weaken production.
"""

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError

_MIN_LENGTH = 8

# Not a complete dictionary — a short guard against the passwords that show up
# first in any credential-stuffing list. Real deployments would check against
# a large breached-password corpus.
_COMMON_PASSWORDS = frozenset(
    {
        "password",
        "password1",
        "password123",
        "12345678",
        "123456789",
        "1234567890",
        "qwerty",
        "qwerty123",
        "qwertyuiop",
        "letmein",
        "welcome",
        "welcome1",
        "admin123",
        "iloveyou",
        "abc12345",
        "football",
        "monkey123",
        "changeme",
        "secret123",
    }
)

_hasher = PasswordHasher()


def hash_password(plain: str) -> str:
    """Return an argon2id hash. A fresh random salt makes every call differ."""
    return _hasher.hash(plain)


def verify_password(plain: str, stored: str) -> bool:
    """Check a password against a stored hash.

    Returns False rather than raising for malformed or empty stored hashes:
    a corrupt row should fail the login, not the request.
    """
    if not stored:
        return False
    try:
        return _hasher.verify(stored, plain)
    except (Argon2Error, InvalidHashError, ValueError, TypeError):
        return False


def validate_password_strength(plain: str) -> None:
    """Raise ValueError if the password is too weak to accept."""
    if len(plain) < _MIN_LENGTH:
        raise ValueError(
            f"Password must contain at least {_MIN_LENGTH} characters"
        )
    if plain.lower() in _COMMON_PASSWORDS:
        raise ValueError("That password is too common; choose another")
