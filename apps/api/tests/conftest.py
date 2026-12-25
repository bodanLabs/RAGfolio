"""Shared fixtures.

The tests run against a real PostgreSQL with pgvector, because tenant isolation and
vector search live in SQL. Only OpenAI and the mail server are replaced.
"""

import os
import tempfile
from dataclasses import dataclass

from cryptography.fernet import Fernet

DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/ragfolio_test",
)
if not DATABASE_URL.rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    raise RuntimeError("The tests delete all data. TEST_DATABASE_URL must name a database ending in _test.")

# The settings are read when the app is imported, so they are set first.
os.environ.update(
    DATABASE_URL=DATABASE_URL,
    JWT_SECRET_KEY="a-secret-key-that-only-the-tests-use",
    ENCRYPTION_KEY=Fernet.generate_key().decode(),
    STORAGE_LOCAL_PATH=os.path.join(tempfile.mkdtemp(prefix="ragfolio-tests-"), "storage"),
    OPENAI_API_KEY="",
    MAIL_SERVER="localhost",
    MAIL_USERNAME="tests",
    MAIL_PASSWORD="tests",
)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

with create_engine(DATABASE_URL, isolation_level="AUTOCOMMIT").connect() as connection:
    connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))

from app.celery_app import celery_app
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app
from tests.fakes import FakeOpenAI

celery_app.conf.task_always_eager = True  # process documents inside the request


@pytest.fixture(autouse=True)
def clean_database():
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture(autouse=True)
def openai(monkeypatch):
    """Replaces OpenAI everywhere and records what the app sent to it."""
    fake = FakeOpenAI()
    monkeypatch.setattr("openai.OpenAI", fake.client)
    monkeypatch.setattr("app.services.llm.OpenAI", fake.client)
    return fake


@pytest.fixture(autouse=True)
def outbox(monkeypatch):
    """Collects e-mails instead of sending them."""
    sent = []

    async def send_message(self, message, template_name=None):
        sent.append(message)

    monkeypatch.setattr("fastapi_mail.FastMail.send_message", send_message)
    return sent


@pytest.fixture
def client():
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def db():
    session = SessionLocal()
    yield session
    session.close()


@dataclass
class Person:
    """A signed-in user, with short names for the requests the tests make most."""

    client: TestClient
    email: str
    headers: dict

    def request(self, method, url, **kwargs):
        return self.client.request(method, url, headers=self.headers, **kwargs)

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)

    def patch(self, url, **kwargs):
        return self.request("PATCH", url, **kwargs)

    def delete(self, url, **kwargs):
        return self.request("DELETE", url, **kwargs)

    def create_org(self, name="Acme", with_key=True):
        response = self.post("/api/organizations", json={"name": name})
        assert response.status_code == 201, response.text
        org_id = response.json()["id"]
        if with_key:
            key = self.post(
                f"/api/organizations/{org_id}/llm-keys",
                json={"key_name": "main", "api_key": f"sk-{name.lower()}"},
            ).json()
            self.post(f"/api/organizations/{org_id}/llm-keys/{key['id']}/activate")
        return org_id

    def upload(self, org_id, name="policy.txt", content="The refund window is 30 days."):
        data = content.encode() if isinstance(content, str) else content
        return self.post("/api/documents/upload", data={"org_id": org_id}, files={"file": (name, data)})

    def documents(self, org_id, **params):
        return self.get("/api/documents", params={"org_id": org_id, **params})

    def start_chat(self, org_id):
        response = self.post("/api/chat/sessions", params={"org_id": org_id}, json={})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def ask(self, org_id, chat_id, question):
        return self.post(
            f"/api/chat/sessions/{chat_id}/messages",
            params={"org_id": org_id},
            json={"content": question},
        )


@pytest.fixture
def sign_up(client):
    def _sign_up(name):
        email = f"{name}@example.com"
        response = client.post("/auth/signup", json={"email": email, "password": "correct horse", "name": name})
        assert response.status_code == 201, response.text
        return Person(client, email, {"Authorization": f"Bearer {response.json()['access_token']}"})

    return _sign_up


@pytest.fixture
def ana(sign_up):
    return sign_up("ana")


@pytest.fixture
def mihai(sign_up):
    return sign_up("mihai")


@pytest.fixture
def join(client, db):
    """Adds a person to an organisation through a real invitation."""

    def _join(admin, org_id, person, role="USER"):
        from app.db.tables import Invitation

        invited = admin.post(f"/api/organizations/{org_id}/invitations", json={"email": person.email, "role": role})
        assert invited.status_code == 201, invited.text
        token = db.get(Invitation, invited.json()["id"]).token
        accepted = client.post(f"/api/organizations/invitations/{token}/accept")
        assert accepted.status_code == 200, accepted.text
        return accepted.json()["member_id"]

    return _join
