import pytest

from dataguard.domain.user import ADMIN, ANALYST, CURATOR, VIEWER
from dataguard.repositories.database import open_database
from dataguard.repositories.user_repository import UserRepository
from dataguard.services.security.passwords import hash_password, verify_password
from dataguard.services.security.users import (
    InvalidUserError,
    LastAdminError,
    UserExistsError,
    UserNotFoundError,
    UserService,
)

PASSWORD = "a long enough password"


@pytest.fixture
def repository(tmp_path):
    return UserRepository(open_database(tmp_path / "test.db"))


@pytest.fixture
def users(repository):
    return UserService(repository)


def test_the_hash_is_not_the_password_and_verifies():
    password_hash = hash_password(PASSWORD)

    assert password_hash != PASSWORD
    assert PASSWORD not in password_hash
    assert password_hash.startswith("$2b$12$")
    assert verify_password(PASSWORD, password_hash)
    assert not verify_password("another password", password_hash)


def test_the_same_password_gives_a_different_hash_each_time():
    assert hash_password(PASSWORD) != hash_password(PASSWORD)


def test_only_the_hash_is_stored(users, repository):
    users.create("ann", PASSWORD, ANALYST)

    stored = repository.password_hash("ann")

    assert stored != PASSWORD and verify_password(PASSWORD, stored)


def test_create_list_change_role_and_deactivate(users):
    users.create("bob", PASSWORD, VIEWER)
    users.create("ann", PASSWORD, ANALYST)

    users.change_role("bob", CURATOR)
    users.deactivate("ann")

    listed = {u.username: (u.role, u.is_active) for u in users.list_users()}
    assert listed == {"ann": (ANALYST, False), "bob": (CURATOR, True)}
    assert [u.username for u in users.list_users()] == ["ann", "bob"]


def test_login_with_the_right_password(users):
    users.create("ann", PASSWORD, ANALYST)

    assert users.authenticate("ann", PASSWORD).username == "ann"
    assert users.authenticate("ann", "wrong password") is None
    assert users.authenticate("nobody", PASSWORD) is None


def test_a_deactivated_user_cannot_log_in(users):
    users.create("ann", PASSWORD, ANALYST)
    users.deactivate("ann")

    assert users.authenticate("ann", PASSWORD) is None


@pytest.mark.parametrize(
    ("username", "password", "role", "message"),
    [
        ("a", PASSWORD, ANALYST, "3 to 50"),
        ("ann smith", PASSWORD, ANALYST, "3 to 50"),
        ("ann", "short", ANALYST, "at least 10"),
        ("ann", "x" * 73, ANALYST, "at most 72 bytes"),
        ("ann", PASSWORD, "superuser", "Unknown role"),
    ],
)
def test_wrong_values_are_refused(users, username, password, role, message):
    with pytest.raises(InvalidUserError, match=message):
        users.create(username, password, role)


def test_a_name_is_used_once(users):
    users.create("ann", PASSWORD, ANALYST)

    with pytest.raises(UserExistsError):
        users.create("ann", PASSWORD, VIEWER)


def test_an_unknown_user(users):
    with pytest.raises(UserNotFoundError):
        users.change_role("nobody", VIEWER)


def test_the_first_admin_is_created_only_when_no_user_exists(users):
    first = users.bootstrap_admin("root", PASSWORD)
    second = users.bootstrap_admin("other", PASSWORD)

    assert first.role == ADMIN
    assert second is None
    assert [u.username for u in users.list_users()] == ["root"]


@pytest.mark.parametrize(("username", "password"), [(None, PASSWORD), ("root", None), ("", "")])
def test_no_first_admin_without_both_values(users, username, password):
    assert users.bootstrap_admin(username, password) is None
    assert users.list_users() == []


def test_the_last_admin_cannot_be_removed(users):
    users.create("root", PASSWORD, ADMIN)

    with pytest.raises(LastAdminError):
        users.deactivate("root")
    with pytest.raises(LastAdminError):
        users.change_role("root", VIEWER)

    users.create("root2", PASSWORD, ADMIN)
    assert users.change_role("root", VIEWER).role == VIEWER
