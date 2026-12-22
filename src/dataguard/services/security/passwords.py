"""Password hashing with bcrypt.

bcrypt adds a random salt to each password and is slow on purpose (2^12 rounds), so a stolen
database does not reveal the passwords and guessing them one by one is expensive. The hash
contains the salt and the number of rounds, so ``verify`` needs nothing else.
"""

from passlib.context import CryptContext

_CONTEXT = CryptContext(schemes=["bcrypt"], bcrypt__rounds=12)


def hash_password(password: str) -> str:
    """Return the bcrypt hash of a password, for example ``$2b$12$...``."""
    return str(_CONTEXT.hash(password))


def verify_password(password: str, password_hash: str) -> bool:
    """Tell whether ``password`` gives ``password_hash``."""
    return bool(_CONTEXT.verify(password, password_hash))
