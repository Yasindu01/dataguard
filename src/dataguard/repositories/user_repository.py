"""Stores users. Design pattern: Repository."""

from datetime import UTC

from sqlalchemy import func, select

from dataguard.domain.user import User
from dataguard.repositories.database import SessionFactory
from dataguard.repositories.models import UserRow


class UserRepository:
    """Reads and writes users. The hash leaves this class only through ``password_hash``."""

    def __init__(self, sessions: SessionFactory) -> None:
        """Keep the session factory."""
        self._sessions = sessions

    def add(self, user: User, password_hash: str) -> None:
        """Save a new user."""
        with self._sessions.begin() as session:
            session.add(
                UserRow(
                    id=user.id,
                    username=user.username,
                    password_hash=password_hash,
                    role=user.role,
                    is_active=user.is_active,
                    created_at=user.created_at,
                )
            )

    def get_by_username(self, username: str) -> User | None:
        """One user, or None."""
        with self._sessions() as session:
            row = session.scalar(select(UserRow).where(UserRow.username == username))
            return None if row is None else _to_user(row)

    def password_hash(self, username: str) -> str | None:
        """The stored hash of a user's password, or None when the user does not exist."""
        with self._sessions() as session:
            return session.scalar(select(UserRow.password_hash).where(UserRow.username == username))

    def list_all(self) -> list[User]:
        """Every user, sorted by name."""
        with self._sessions() as session:
            return [
                _to_user(r) for r in session.scalars(select(UserRow).order_by(UserRow.username))
            ]

    def count(self) -> int:
        """How many users exist."""
        with self._sessions() as session:
            return session.scalar(select(func.count()).select_from(UserRow)) or 0

    def update(self, user: User) -> None:
        """Save a new role or active flag."""
        with self._sessions.begin() as session:
            row = session.get_one(UserRow, user.id)
            row.role = user.role
            row.is_active = user.is_active


def _to_user(row: UserRow) -> User:
    """Copy a database row to a domain object. SQLite does not store the time zone."""
    return User(row.id, row.username, row.role, row.is_active, row.created_at.replace(tzinfo=UTC))
