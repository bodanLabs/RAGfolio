"""Asking questions: the answer has to come from the documents, and say so."""


def contents(chat):
    return [message["content"] for message in chat]


def test_an_answer_names_the_document_it_came_from(ana, openai):
    org = ana.create_org()
    ana.upload(org, "refunds.txt", "The refund window is 30 days.")
    ana.upload(org, "holidays.txt", "Everyone has 25 holiday days.")

    answer = ana.ask(org, ana.start_chat(org), "How long is the refund window?").json()

    assert answer["content"] == "You have 30 days."
    assert [source["file_name"] for source in answer["sources"]] == ["refunds.txt"]
    assert answer["sources"][0]["text_preview"] == "The refund window is 30 days."
    assert answer["sources"][0]["relevance_score"] > 0.99


def test_the_model_only_gets_the_relevant_text(ana, openai):
    org = ana.create_org()
    ana.upload(org, "refunds.txt", "The refund window is 30 days.")
    ana.upload(org, "holidays.txt", "Everyone has 25 holiday days.")

    ana.ask(org, ana.start_chat(org), "How long is the refund window?")

    prompt = "\n".join(contents(openai.questions[0]))
    assert "The refund window is 30 days." in prompt
    assert "holiday" not in prompt


def test_without_a_matching_document_it_says_so_and_does_not_ask_the_model(ana, openai):
    org = ana.create_org()
    ana.upload(org, "holidays.txt", "Everyone has 25 holiday days.")

    answer = ana.ask(org, ana.start_chat(org), "What is the password rule?").json()

    assert "couldn't find relevant information" in answer["content"]
    assert answer["sources"] == []
    assert openai.questions == []


def test_deleted_documents_are_no_longer_used(ana):
    org = ana.create_org()
    document = ana.upload(org).json()["id"]
    ana.delete(f"/api/documents/{document}?org_id={org}")

    answer = ana.ask(org, ana.start_chat(org), "How long is the refund window?").json()

    assert answer["sources"] == []


def test_the_question_is_sent_to_the_model_once(ana, openai):
    org = ana.create_org()
    ana.upload(org)

    ana.ask(org, ana.start_chat(org), "How long is the refund window?")

    assert contents(openai.questions[0]).count("How long is the refund window?") == 1


def test_a_long_conversation_keeps_its_latest_messages(ana, openai):
    org = ana.create_org()
    ana.upload(org)
    chat = ana.start_chat(org)

    for number in range(1, 13):
        assert ana.ask(org, chat, f"refund question {number}").status_code == 200

    remembered = contents(openai.questions[-1])
    assert "refund question 11" in remembered
    assert "refund question 1" not in remembered


def test_reopening_a_long_chat_shows_its_latest_messages(ana):
    org = ana.create_org()
    ana.upload(org)
    chat = ana.start_chat(org)
    for number in range(1, 5):
        ana.ask(org, chat, f"refund question {number}")

    shown = ana.get(f"/api/chat/sessions/{chat}/messages", params={"org_id": org, "limit": 4}).json()

    questions = [message["content"] for message in shown if message["role"] == "user"]
    assert questions == ["refund question 3", "refund question 4"]


def test_messages_and_sources_are_still_there_after_a_reload(ana):
    org = ana.create_org()
    ana.upload(org)
    chat = ana.start_chat(org)
    ana.ask(org, chat, "How long is the refund window?")

    question, answer = ana.get(f"/api/chat/sessions/{chat}/messages", params={"org_id": org}).json()

    assert (question["role"], answer["role"]) == ("user", "assistant")
    assert [source["file_name"] for source in answer["sources"]] == ["policy.txt"]


def test_the_first_question_names_the_chat(ana, openai):
    org = ana.create_org()
    ana.upload(org)
    chat = ana.start_chat(org)
    openai.answer = "Refund window"

    ana.ask(org, chat, "How long is the refund window?")

    assert ana.get(f"/api/chat/sessions/{chat}", params={"org_id": org}).json()["title"] == "Refund window"


def test_without_an_openai_key_the_error_is_clear(ana):
    org = ana.create_org(with_key=False)

    response = ana.ask(org, ana.start_chat(org), "How long is the refund window?")

    assert response.status_code == 400
    assert "No active LLM API key" in response.json()["detail"]


def test_when_openai_fails_no_half_conversation_is_saved(ana, openai):
    org = ana.create_org()
    ana.upload(org)
    chat = ana.start_chat(org)
    openai.error = RuntimeError("OpenAI is down")

    assert ana.ask(org, chat, "How long is the refund window?").status_code == 400
    assert ana.get(f"/api/chat/sessions/{chat}/messages", params={"org_id": org}).json() == []


def test_requests_without_an_organisation_get_a_clear_answer(ana):
    assert ana.get("/api/chat/sessions").status_code == 400
