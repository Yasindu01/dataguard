"""The access matrix: which role may do which action.

It is written once, here, as data. The API checks it in one place (``api/security.py``);
every endpoint only says which action it needs.

| Action           | Admin | Ontology Curator | Analyst | Viewer |
|------------------|-------|------------------|---------|--------|
| manage users     |   ✓   |                  |         |        |
| change ontology  |       |        ✓         |         |        |
| work with data   |       |                  |    ✓    |        |
| read             |   ✓   |        ✓         |    ✓    |   ✓    |

- change ontology: propose, approve, reject and publish ontology changes; activate versions.
- work with data: upload and delete datasets, propose and confirm mappings, validate, run
  and explain assessments, delete one's own runs.
- read: datasets, runs, reports, ontology changes and versions.
"""

from dataguard.domain.user import ADMIN, ANALYST, CURATOR, VIEWER

MANAGE_USERS = "manage users"
CHANGE_ONTOLOGY = "change ontology"
WORK_WITH_DATA = "work with data"
READ = "read"
ACTIONS = (MANAGE_USERS, CHANGE_ONTOLOGY, WORK_WITH_DATA, READ)

PERMISSIONS: dict[str, frozenset[str]] = {
    ADMIN: frozenset({MANAGE_USERS, READ}),
    CURATOR: frozenset({CHANGE_ONTOLOGY, READ}),
    ANALYST: frozenset({WORK_WITH_DATA, READ}),
    VIEWER: frozenset({READ}),
}


def allowed_actions(role: str) -> list[str]:
    """The actions of a role, in the order of the matrix. The user interface reads them."""
    return [action for action in ACTIONS if is_allowed(role, action)]


def is_allowed(role: str, action: str) -> bool:
    """Tell whether a role may do an action. An unknown role may do nothing."""
    return action in PERMISSIONS.get(role, frozenset())
