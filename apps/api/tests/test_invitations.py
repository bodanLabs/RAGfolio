"""Inviting people to an organisation."""

from datetime import datetime, timedelta

import pytest

from app.db.tables import Invitation


@pytest.fixture
def org(ana):
    return ana.create_org()


def invite(person, org, email="ioana@example.com", role="USER"):
    return person.post(f"/api/organizations/{org}/invitations", json={"email": email, "role": role})


def accept(client, token, **body):
    return client.post(f"/api/organizations/invitations/{token}/accept", json=body or None)


def test_an_invited_person_can_create_an_account_and_join(client, ana, org, db):
    invite(ana, org)
    token = db.query(Invitation).one().token

    assert accept(client, token, password="correct horse", name="Ioana").status_code == 200

    login = client.post("/auth/login", json={"email": "ioana@example.com", "password": "correct horse"}).json()
    orgs = client.get("/api/organizations", headers={"Authorization": f"Bearer {login['access_token']}"}).json()
    assert [entry["id"] for entry in orgs] == [org]


def test_the_invitation_email_is_sent_with_a_working_link(ana, org, outbox, db):
    invite(ana, org)

    assert len(outbox) == 1
    assert "ioana@example.com" in str(outbox[0].recipients)
    assert db.query(Invitation).one().token in outbox[0].body


def test_the_secret_token_is_not_in_the_response(ana, org, db):
    response = invite(ana, org)

    assert db.query(Invitation).one().token not in response.text


def test_an_invitation_works_once(client, ana, org, db):
    invite(ana, org)
    token = db.query(Invitation).one().token
    accept(client, token, password="correct horse")

    assert accept(client, token, password="correct horse").status_code == 400


def test_an_expired_invitation_is_refused(client, ana, org, db):
    invite(ana, org)
    invitation = db.query(Invitation).one()
    token = invitation.token
    invitation.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.commit()

    assert accept(client, token, password="correct horse").status_code == 400


def test_a_revoked_invitation_is_refused(client, ana, org, db):
    invitation = invite(ana, org).json()["id"]
    token = db.get(Invitation, invitation).token

    assert ana.delete(f"/api/organizations/{org}/invitations/{invitation}").status_code == 204
    assert accept(client, token, password="correct horse").status_code == 400


def test_resending_replaces_the_old_link(client, ana, org, outbox, db):
    first = invite(ana, org).json()["id"]
    old_token = db.get(Invitation, first).token

    response = ana.post(f"/api/organizations/{org}/invitations/{first}/resend")

    assert response.status_code == 200, response.text
    new_token = db.get(Invitation, response.json()["id"]).token
    assert len(outbox) == 2
    assert accept(client, old_token, password="correct horse").status_code == 400
    assert accept(client, new_token, password="correct horse").status_code == 200


def test_the_same_person_is_not_invited_twice(ana, org):
    assert invite(ana, org).status_code == 201
    assert invite(ana, org).status_code == 400


def test_members_are_not_invited_again(ana, org):
    assert invite(ana, org, email=ana.email).status_code == 400


def test_a_new_account_needs_a_password(client, ana, org, db):
    invite(ana, org)

    assert accept(client, db.query(Invitation).one().token).status_code == 400


def test_the_list_filters_by_status_and_explains_mistakes(ana, org):
    invite(ana, org)
    url = f"/api/organizations/{org}/invitations"

    assert len(ana.get(url, params={"status": "pending"}).json()) == 1
    assert ana.get(url, params={"status": "accepted"}).json() == []
    assert ana.get(url, params={"status": "nonsense"}).status_code == 400
