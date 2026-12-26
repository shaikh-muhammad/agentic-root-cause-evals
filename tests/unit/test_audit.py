import sqlite3

import pytest
from arc_api import db


@pytest.fixture(autouse=True)
def entries(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_FILE", tmp_path / "api.db")
    db.prepare([])
    with db.connect() as conn:
        db.add_audit(conn, "engineer", "signed_in")
        db.add_audit(conn, "viewer", "signed_in")
    return db.list_audit(10)


@pytest.mark.req("R6")
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit SET who = 'nobody'",
        "DELETE FROM audit",
        "DELETE FROM audit WHERE id = 1",
        "INSERT OR REPLACE INTO audit VALUES (1, 'now', 'nobody', 'x', NULL, '')",
        "INSERT INTO audit VALUES (1, 'now', 'nobody', 'x', NULL, '') "
        "ON CONFLICT (id) DO UPDATE SET who = excluded.who",
    ],
)
def test_the_database_refuses_to_change_an_entry(entries, statement):
    with pytest.raises(sqlite3.IntegrityError, match="audit entries cannot be"):
        with db.connect() as conn:
            conn.execute(statement)

    assert db.list_audit(10) == entries
    assert [entry["who"] for entry in entries] == ["viewer", "engineer"]


def test_only_the_newest_entries_are_listed(entries):
    assert db.list_audit(1) == entries[:1]


@pytest.mark.req("R6")
def test_entries_and_their_protection_survive_a_restart(entries):
    db.prepare([])

    assert db.list_audit(10) == entries
    with pytest.raises(sqlite3.IntegrityError):
        with db.connect() as conn:
            conn.execute("DELETE FROM audit")
