from datetime import timedelta

import pytest
from arc_api import auth, clock, db
from arc_api.errors import ApiError
from arc_api.models import Credentials


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_FILE", tmp_path / "api.db")
    db.prepare(auth.DEMO_USERS)
    return tmp_path / "api.db"


@pytest.mark.req("R1")
def test_only_the_right_password_is_accepted():
    stored = auth.hash_password("right")

    assert auth.check_password("right", stored)
    for wrong in ("wrong", "Right", "right ", ""):
        assert not auth.check_password(wrong, stored)


def test_same_password_gets_a_different_hash_every_time():
    first, second = auth.hash_password("secret"), auth.hash_password("secret")

    assert first != second
    assert "secret" not in first


def test_database_holds_no_password_and_no_cookie_value(database):
    _, token = auth.sign_in(Credentials(username="viewer", password="viewer-demo"))

    stored = database.read_bytes()
    assert b"viewer-demo" not in stored
    assert token.encode() not in stored


@pytest.mark.req("R8")
def test_session_ends_after_twelve_hours(monkeypatch):
    start = clock.now()
    monkeypatch.setattr(clock, "now", lambda: start)
    _, token = auth.sign_in(Credentials(username="viewer", password="viewer-demo"))

    monkeypatch.setattr(clock, "now", lambda: start + timedelta(hours=12, seconds=-1))
    assert auth.require_user(token).username == "viewer"

    monkeypatch.setattr(clock, "now", lambda: start + timedelta(hours=12))
    with pytest.raises(ApiError) as error:
        auth.require_user(token)
    assert error.value.status == 401
