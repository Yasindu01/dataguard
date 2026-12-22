"""Users and their roles."""

from dataclasses import dataclass
from datetime import datetime

ADMIN = "admin"
CURATOR = "curator"
ANALYST = "analyst"
VIEWER = "viewer"
ROLES = (ADMIN, CURATOR, ANALYST, VIEWER)


@dataclass(frozen=True)
class User:
    """A person who can log in. The password hash is never part of this object."""

    id: str
    username: str
    role: str
    is_active: bool
    created_at: datetime
