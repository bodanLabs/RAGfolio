"""What members may do, and what is left to admins."""

import pytest

ADMIN_ONLY = [
    ("PATCH", "/api/organizations/{org}", {"name": "Renamed"}),
    ("DELETE", "/api/organizations/{org}", None),
    ("PATCH", "/api/organizations/{org}/members/1/role", {"role": "USER"}),
    ("DELETE", "/api/organizations/{org}/members/1", None),
    ("GET", "/api/organizations/{org}/invitations", None),
    ("POST", "/api/organizations/{org}/invitations", {"email": "x@example.com"}),
    ("GET", "/api/organizations/{org}/llm-keys", None),
    ("POST", "/api/organizations/{org}/llm-keys", {"key_name": "x", "api_key": "x"}),
    ("DELETE", "/api/organizations/{org}/llm-keys/1", None),
    ("DELETE", "/api/documents/1?org_id={org}", None),
    ("POST", "/api/documents/1/reprocess?org_id={org}", None),
]


@pytest.mark.parametrize("method, url, body", ADMIN_ONLY)
def test_members_cannot_do_what_only_admins_may(ana, mihai, join, method, url, body):
    org = ana.create_org()
    ana.upload(org)
    join(ana, org, mihai)

    assert mihai.request(method, url.format(org=org), json=body).status_code == 403


def test_members_can_work_with_documents_and_chat(ana, mihai, join):
    org = ana.create_org()
    join(ana, org, mihai)

    assert mihai.upload(org).status_code == 201
    assert mihai.documents(org).json()["pagination"]["total"] == 1
    assert mihai.ask(org, mihai.start_chat(org), "What is the refund rule?").status_code == 200


def test_an_admin_can_promote_a_member(ana, mihai, join):
    org = ana.create_org()
    member = join(ana, org, mihai)

    response = ana.patch(f"/api/organizations/{org}/members/{member}/role", json={"role": "ADMIN"})

    assert response.json()["role"] == "ADMIN"
    assert mihai.get(f"/api/organizations/{org}/llm-keys").status_code == 200


def test_a_removed_member_loses_access_at_once(ana, mihai, join):
    org = ana.create_org()
    join(ana, org, mihai)
    user_id = mihai.get("/auth/me").json()["id"]

    assert ana.delete(f"/api/organizations/{org}/members/{user_id}").status_code == 204
    assert mihai.documents(org).status_code == 403


def test_unknown_roles_are_refused(ana, mihai, join):
    org = ana.create_org()
    member = join(ana, org, mihai)

    response = ana.patch(f"/api/organizations/{org}/members/{member}/role", json={"role": "OWNER"})

    assert response.status_code == 400
