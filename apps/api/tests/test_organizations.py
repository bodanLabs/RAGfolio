"""Organisations, their OpenAI keys and their usage figures."""

from app.db.tables import LLMApiKey


def test_the_creator_becomes_admin(ana):
    org = ana.create_org()

    members = ana.get(f"/api/organizations/{org}/members").json()

    assert [(member["user"]["email"], member["role"]) for member in members] == [(ana.email, "ADMIN")]


def test_two_organisations_can_have_the_same_name(ana, mihai):
    first = ana.post("/api/organizations", json={"name": "Acme"}).json()
    second = mihai.post("/api/organizations", json={"name": "Acme"}).json()

    assert (first["slug"], second["slug"]) == ("acme", "acme-1")


def test_people_only_see_their_own_organisations(ana, mihai):
    ana.create_org("Acme")
    mihai.create_org("Beta")

    assert [org["name"] for org in ana.get("/api/organizations").json()] == ["Acme"]


def test_the_usage_page_shows_what_is_stored(ana):
    org = ana.create_org()
    ana.upload(org)
    ana.start_chat(org)

    response = ana.get(f"/api/organizations/{org}/stats")

    assert response.status_code == 200, response.text
    stats = response.json()
    assert (stats["file_count"], stats["total_chunks"], stats["total_size"]) == (1, 1, 29)
    assert (stats["current_documents"], stats["current_chat_sessions"]) == (1, 1)


def test_openai_keys_are_encrypted_and_never_shown_again(ana, db):
    org = ana.create_org("Acme")

    stored = db.query(LLMApiKey).one().api_key_encrypted

    assert "sk-acme" not in stored
    assert "sk-acme" not in ana.get(f"/api/organizations/{org}/llm-keys").text


def test_only_one_key_is_active_at_a_time(ana):
    org = ana.create_org()
    url = f"/api/organizations/{org}/llm-keys"
    second = ana.post(url, json={"key_name": "second", "api_key": "sk-second"}).json()["id"]

    ana.post(f"{url}/{second}/activate")

    assert [key["key_name"] for key in ana.get(url).json() if key["is_active"]] == ["second"]


def test_new_keys_stay_off_until_someone_activates_them(ana):
    org = ana.create_org(with_key=False)

    key = ana.post(f"/api/organizations/{org}/llm-keys", json={"key_name": "a", "api_key": "sk-a"}).json()

    assert key["is_active"] is False


def test_the_health_check_answers(client):
    assert client.get("/health").json() == {"status": "healthy"}
