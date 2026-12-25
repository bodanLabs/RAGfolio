"""Uploading, processing and deleting documents."""

import io
from pathlib import Path

import pytest
from docx import Document as Docx

from app.db.tables import Document, DocumentChunk, OrganizationQuota
from app.settings import settings

STORAGE = Path(settings.storage_local_path)


def docx(*paragraphs):
    file, buffer = Docx(), io.BytesIO()
    for paragraph in paragraphs:
        file.add_paragraph(paragraph)
    file.save(buffer)
    return buffer.getvalue()


def pdf(text):
    """The smallest PDF that holds one line of text."""
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (number, body)
    table = b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    size = len(objects) + 1
    return out + b"xref\n0 %d\n0000000000 65535 f \n%strailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (
        size, table, size, len(out))


@pytest.mark.parametrize(
    "name, content",
    [
        ("rules.txt", "The refund window is 30 days."),
        ("rules.docx", docx("The refund window is 30 days.")),
        ("rules.pdf", pdf("The refund window is 30 days.")),
        ("RULES.TXT", "The refund window is 30 days."),
    ],
)
def test_supported_files_become_searchable(ana, db, name, content):
    org = ana.create_org()

    assert ana.upload(org, name, content).status_code == 201

    document = ana.documents(org).json()["items"][0]
    assert (document["status"], document["chunk_count"]) == ("READY", 1)
    assert "refund window is 30 days" in db.query(DocumentChunk).one().text_content


@pytest.mark.timeout(20)
def test_a_document_of_several_pages_is_processed(ana):
    org = ana.create_org()

    ana.upload(org, "handbook.txt", "Every refund needs a receipt. " * 500)

    document = ana.documents(org).json()["items"][0]
    assert document["status"] == "READY"
    assert document["chunk_count"] == 5


@pytest.mark.parametrize("name", ["malware.exe", "no-extension", "archive.zip"])
def test_other_file_types_are_refused(ana, name):
    org = ana.create_org()

    assert ana.upload(org, name).status_code == 400
    assert ana.documents(org).json()["items"] == []


def test_files_over_the_size_limit_are_refused(ana, monkeypatch):
    monkeypatch.setattr(settings, "max_file_size_mb", 0)

    assert ana.upload(ana.create_org()).status_code == 400


@pytest.mark.parametrize("name", ["../../escaped.txt", str(STORAGE.parent / "escaped.txt")])
def test_a_file_name_cannot_escape_the_storage_folder(ana, name):
    ana.upload(ana.create_org(), name)

    assert not (STORAGE.parent / "escaped.txt").exists()


def test_a_file_name_cannot_overwrite_another_organisations_file(ana, mihai, db):
    victim = ana.create_org("Acme")
    ana.upload(victim, "policy.txt", "The refund window is 30 days.")
    file = STORAGE / db.query(Document).one().file_path

    mihai.upload(mihai.create_org("Beta"), f"../{victim}/{file.name}", "The refund window is 999 days.")

    assert file.read_text() == "The refund window is 30 days."


def test_two_files_with_the_same_name_do_not_overwrite_each_other(ana, db):
    org = ana.create_org()
    first = ana.upload(org, "notes.txt", "refund: 30 days").json()["id"]
    second = ana.upload(org, "notes.txt", "holiday: 25 days").json()["id"]

    ana.delete(f"/api/documents/{second}?org_id={org}")
    ana.post(f"/api/documents/{first}/reprocess?org_id={org}")

    assert db.get(Document, first).status.value == "READY"
    assert db.query(DocumentChunk).filter_by(document_id=first).one().text_content == "refund: 30 days"


def test_a_failure_is_shown_on_the_document_instead_of_hidden(ana, openai):
    org = ana.create_org()
    openai.error = RuntimeError("OpenAI is down")

    ana.upload(org)

    document = ana.documents(org).json()["items"][0]
    assert document["status"] == "FAILED"
    assert "OpenAI is down" in document["error_message"]


def test_a_document_without_text_fails_with_a_reason(ana):
    org = ana.create_org()

    ana.upload(org, "blank.txt", "   ")

    document = ana.documents(org).json()["items"][0]
    assert document["status"] == "FAILED"
    assert "No text" in document["error_message"]


def test_one_document_can_be_opened(ana):
    org = ana.create_org()
    document = ana.upload(org).json()["id"]

    response = ana.get(f"/api/documents/{document}", params={"org_id": org})

    assert response.status_code == 200, response.text
    assert response.json()["file_name"] == "policy.txt"


def test_the_list_can_be_filtered_searched_and_paged(ana):
    org = ana.create_org()
    for name in ("invoice-1.txt", "invoice-2.txt", "handbook.txt"):
        ana.upload(org, name)

    found = ana.documents(org, search="invoice").json()
    page = ana.documents(org, page_size=2).json()

    assert {item["file_name"] for item in found["items"]} == {"invoice-1.txt", "invoice-2.txt"}
    assert found["pagination"]["total"] == 2
    assert (len(page["items"]), page["pagination"]["has_next"]) == (2, True)
    assert ana.documents(org, status="failed").json()["items"] == []


def test_bad_list_requests_get_a_clear_answer(ana):
    org = ana.create_org()

    assert ana.get("/api/documents").status_code == 400
    assert ana.documents(org, status="nonsense").status_code == 400


def test_the_document_limit_is_enforced(ana, db):
    org = ana.create_org()
    db.query(OrganizationQuota).filter_by(organization_id=org).update({"max_documents": 1})
    db.commit()

    assert ana.upload(org, "one.txt").status_code == 201
    refused = ana.upload(org, "two.txt")

    assert refused.status_code == 400
    assert "limit reached" in refused.json()["detail"]


def test_usage_goes_back_to_zero_after_reprocessing_and_deleting(ana, db):
    org = ana.create_org()
    document = ana.upload(org).json()["id"]

    def usage():
        db.expire_all()
        quota = db.query(OrganizationQuota).filter_by(organization_id=org).one()
        return quota.current_documents, quota.current_chunks, quota.current_storage_bytes

    assert usage() == (1, 1, 29)
    ana.post(f"/api/documents/{document}/reprocess?org_id={org}")
    assert usage() == (1, 1, 29)
    ana.delete(f"/api/documents/{document}?org_id={org}")
    assert usage() == (0, 0, 0)


def test_deleting_removes_the_file_from_disk(ana, db):
    org = ana.create_org()
    document = ana.upload(org).json()["id"]
    file = STORAGE / db.get(Document, document).file_path
    assert file.exists()

    assert ana.delete(f"/api/documents/{document}?org_id={org}").status_code == 204

    assert not file.exists()
    assert ana.documents(org).json()["items"] == []
