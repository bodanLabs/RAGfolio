"""One customer must never see or change another customer's data."""

import pytest

from app.db.enums import UserRoleEnum
from app.db.tables import OrganizationMember

ORG_ENDPOINTS = [
    ("GET", "/api/organizations/{org}"),
    ("PATCH", "/api/organizations/{org}"),
    ("DELETE", "/api/organizations/{org}"),
    ("GET", "/api/organizations/{org}/stats"),
    ("GET", "/api/organizations/{org}/members"),
    ("PATCH", "/api/organizations/{org}/members/1/role"),
    ("DELETE", "/api/organizations/{org}/members/1"),
    ("GET", "/api/organizations/{org}/invitations"),
    ("POST", "/api/organizations/{org}/invitations"),
    ("GET", "/api/organizations/{org}/llm-keys"),
    ("POST", "/api/organizations/{org}/llm-keys"),
    ("DELETE", "/api/organizations/{org}/llm-keys/1"),
    ("POST", "/api/organizations/{org}/llm-keys/1/activate"),
    ("GET", "/api/documents?org_id={org}"),
    ("GET", "/api/documents/1?org_id={org}"),
    ("DELETE", "/api/documents/1?org_id={org}"),
    ("POST", "/api/documents/1/reprocess?org_id={org}"),
    ("GET", "/api/documents/organizations/{org}/stats"),
    ("GET", "/api/chat/sessions?org_id={org}"),
    ("POST", "/api/chat/sessions?org_id={org}"),
]
BODY = {"name": "Taken over", "role": "ADMIN", "email": "x@example.com", "key_name": "x", "api_key": "x"}


@pytest.mark.parametrize("method, url", ORG_ENDPOINTS)
def test_outsiders_are_refused_everywhere(ana, mihai, method, url):
    org = ana.create_org()
    ana.upload(org)

    response = mihai.request(method, url.format(org=org), json=BODY if method in ("POST", "PATCH") else None)

    assert response.status_code == 403, response.text


@pytest.mark.parametrize("method, url", ORG_ENDPOINTS)
def test_visitors_without_an_account_are_refused_everywhere(client, ana, method, url):
    org = ana.create_org()

    response = client.request(method, url.format(org=org), json=BODY if method in ("POST", "PATCH") else None)

    assert response.status_code == 401


def test_an_admin_cannot_change_roles_in_another_organisation(ana, mihai, sign_up, join, db):
    """Being an admin somewhere must not give any power elsewhere."""
    org = ana.create_org("Acme")
    ioana = sign_up("ioana")
    member = join(ana, org, ioana)
    own_org = mihai.create_org("Mihai Ltd")

    response = mihai.patch(f"/api/organizations/{own_org}/members/{member}/role", json={"role": "ADMIN"})

    assert response.status_code == 404
    assert db.get(OrganizationMember, member).role == UserRoleEnum.USER


def test_documents_and_keys_cannot_be_reached_through_your_own_organisation(ana, mihai):
    org = ana.create_org()
    document = ana.upload(org).json()["id"]
    key = ana.get(f"/api/organizations/{org}/llm-keys").json()[0]["id"]
    own = mihai.create_org("Mihai Ltd")

    assert mihai.get(f"/api/documents/{document}?org_id={own}").status_code == 404
    assert mihai.delete(f"/api/documents/{document}?org_id={own}").status_code == 404
    assert mihai.delete(f"/api/organizations/{own}/llm-keys/{key}").status_code == 404


def test_answers_never_use_another_organisations_documents(ana, mihai, openai):
    ana.upload(ana.create_org("Acme"), "secret.txt", "Acme refund rule: VIP customers get 90 days.")
    own = mihai.create_org("Mihai Ltd")
    mihai.upload(own, "ours.txt", "Our refund rule: 14 days.")

    answer = mihai.ask(own, mihai.start_chat(own), "What is the refund rule?").json()

    assert [source["file_name"] for source in answer["sources"]] == ["ours.txt"]
    assert "90 days" not in str(openai.chats)


def test_each_organisation_uses_its_own_openai_key(ana, mihai, openai):
    ana.create_org("Acme")
    own = mihai.create_org("Beta")

    mihai.upload(own)

    assert set(openai.api_keys) == {"sk-beta"}


def test_colleagues_cannot_read_each_others_chats(ana, mihai, join):
    org = ana.create_org()
    join(ana, org, mihai)
    chat = ana.start_chat(org)

    assert mihai.get(f"/api/chat/sessions/{chat}?org_id={org}").status_code == 404
    assert mihai.get(f"/api/chat/sessions/{chat}/messages?org_id={org}").json() == []
    assert mihai.delete(f"/api/chat/sessions/{chat}?org_id={org}").status_code == 404


def test_a_deleted_organisation_is_gone_for_everyone(ana):
    org = ana.create_org()
    assert ana.delete(f"/api/organizations/{org}").status_code == 204

    assert ana.get(f"/api/organizations/{org}").status_code == 404
    assert ana.documents(org).status_code == 404
