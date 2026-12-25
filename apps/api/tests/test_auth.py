"""Accounts and tokens."""

from datetime import timedelta

import jwt
import pytest

from app.db.tables import UserRecord
from app.settings import settings
from app.utils.auth import create_access_token


def me(client, token):
    return client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})


def test_signing_up_logs_you_in(client, ana):
    assert ana.get("/auth/me").json()["email"] == "ana@example.com"


def test_login_works_with_the_right_password_only(client, ana):
    def login(password):
        return client.post("/auth/login", json={"email": ana.email, "password": password})

    assert login("correct horse").status_code == 200
    assert login("wrong horse").status_code == 401


def test_login_does_not_reveal_whether_an_account_exists(client, ana):
    known = client.post("/auth/login", json={"email": ana.email, "password": "nope"})
    unknown = client.post("/auth/login", json={"email": "nobody@example.com", "password": "nope"})

    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())


def test_an_email_can_only_be_used_once(client, ana):
    again = client.post("/auth/signup", json={"email": ana.email, "password": "another one"})

    assert again.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"email": "not-an-email", "password": "correct horse"},
        {"email": "ana@example.com", "password": "short"},
        {"email": "ana@example.com", "password": "correct horse", "is_admin": True},
    ],
)
def test_bad_sign_ups_are_refused(client, body):
    assert client.post("/auth/signup", json=body).status_code == 422


def test_passwords_are_stored_hashed_and_never_returned(client, ana, db):
    stored = db.query(UserRecord).one().password_hash

    assert stored.startswith("$2b$")
    assert "password" not in ana.get("/auth/me").text


def test_expired_and_forged_tokens_are_refused(client, ana):
    expired = create_access_token({"sub": "1"}, expires_delta=timedelta(seconds=-1))
    forged = jwt.encode({"sub": "1"}, "another-secret-key-of-enough-length!", algorithm="HS256")
    unsigned = jwt.encode({"sub": "1"}, None, algorithm="none")

    assert settings.jwt_secret_key != "another-secret-key-of-enough-length!"
    for token in (expired, forged, unsigned, "nonsense"):
        assert me(client, token).status_code == 401


def test_a_token_for_a_missing_user_is_refused(client):
    assert me(client, create_access_token({"sub": "999"})).status_code == 401
