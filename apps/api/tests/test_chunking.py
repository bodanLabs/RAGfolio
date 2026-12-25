"""Splitting documents: nothing may be lost, and it has to finish."""

import pytest

from app.services.chunking import ChunkingService

# 25 tokens are about 100 characters, 5 tokens of overlap about 20.
SMALL = dict(chunk_size=25, overlap=5)


def words(count):
    return " ".join(f"word{i}" for i in range(count))


@pytest.mark.timeout(5)
@pytest.mark.parametrize("length", [1, 799, 800, 801, 3_999, 4_000, 4_001, 25_000])
def test_finishes_for_every_document_length(length):
    chunks = ChunkingService().chunk_text("x" * length)

    assert chunks[-1].char_end == length
    assert len(chunks) <= length // 3_200 + 1


@pytest.mark.timeout(5)
def test_no_text_is_lost_between_chunks():
    text = words(200)
    chunks = ChunkingService(**SMALL).chunk_text(text)

    assert chunks[0].char_start == 0
    assert chunks[-1].char_end == len(text)
    for before, after in zip(chunks, chunks[1:]):
        assert before.char_start < after.char_start <= before.char_end


@pytest.mark.timeout(5)
def test_chunks_overlap_so_a_sentence_on_the_border_stays_findable():
    chunks = ChunkingService(**SMALL).chunk_text(words(200))

    for before, after in zip(chunks, chunks[1:]):
        assert before.char_end - after.char_start == 20


@pytest.mark.timeout(5)
def test_positions_point_back_to_the_original_text():
    text = words(200)

    for chunk in ChunkingService(**SMALL).chunk_text(text):
        assert text[chunk.char_start : chunk.char_end].strip() == chunk.text


@pytest.mark.timeout(5)
def test_chunks_stay_within_the_size_limit_and_are_numbered_in_order():
    chunks = ChunkingService(**SMALL).chunk_text(words(200))

    assert max(len(chunk.text) for chunk in chunks) <= 100
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))


@pytest.mark.timeout(5)
def test_prefers_to_split_between_paragraphs():
    first, second = "a" * 70, "b" * 70

    chunks = ChunkingService(chunk_size=25, overlap=0).chunk_text(f"{first}\n\n{second}")

    assert [chunk.text for chunk in chunks] == [first, second]


@pytest.mark.timeout(5)
@pytest.mark.parametrize("text", ["", "   \n\n  "])
def test_empty_documents_give_no_chunks(text):
    assert ChunkingService().chunk_text(text) == []


@pytest.mark.timeout(5)
def test_an_overlap_as_large_as_the_chunk_still_finishes():
    chunks = ChunkingService(chunk_size=5, overlap=5).chunk_text("x" * 100)

    assert chunks[-1].char_end == 100
