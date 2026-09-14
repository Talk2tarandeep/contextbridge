"""PLAN §9.1 stages 4-6: turn parsing, noise removal, and chunking."""

from contextbridge_core.domain.chunk import Turn, chunk_turns, clean_turns, parse_turns


def test_text_with_no_markers_is_one_unknown_turn() -> None:
    (turn,) = parse_turns("Just some free-form notes about the project.")
    assert turn.role == "unknown"


def test_role_markers_split_into_turns() -> None:
    text = "User: I want to use Postgres.\n\nAssistant: Great choice, here's why."
    turns = parse_turns(text)
    assert [t.role for t in turns] == ["user", "assistant"]
    assert turns[0].text == "I want to use Postgres."
    assert turns[1].text.startswith("Great choice")


def test_bold_markdown_role_markers_are_recognized() -> None:
    text = "**Claude:** Let's set up FastAPI.\n\n**Human:** Sounds good."
    turns = parse_turns(text)
    assert [t.role for t in turns] == ["assistant", "user"]


def test_clean_turns_drops_filler_only_turns() -> None:
    turns = [Turn("user", "Sounds good"), Turn("assistant", "Let's use PostgreSQL for the ledger.")]
    cleaned = clean_turns(turns)
    assert len(cleaned) == 1
    assert cleaned[0].role == "assistant"


def test_clean_turns_collapses_long_code_blocks() -> None:
    long_code = "\n".join(f"line {i}" for i in range(100))
    turns = [Turn("assistant", f"Here is the code:\n```python\n{long_code}\n```")]
    (cleaned,) = clean_turns(turns)
    assert "line 50" not in cleaned.text
    assert "[code block omitted:" in cleaned.text and "lines]" in cleaned.text


def test_short_code_blocks_are_kept() -> None:
    short_code = "print('hi')"
    turns = [Turn("assistant", f"```python\n{short_code}\n```")]
    (cleaned,) = clean_turns(turns)
    assert short_code in cleaned.text


def test_chunk_turns_keeps_every_turn_and_is_turn_aligned() -> None:
    turns = [Turn("user", f"message number {i} " * 50) for i in range(20)]
    chunks = chunk_turns(turns, target_tokens=200, overlap_ratio=0.1)
    assert len(chunks) > 1
    # Every turn's text appears in at least one chunk (nothing is dropped).
    for i in range(20):
        assert any(f"message number {i} " in chunk.text for chunk in chunks)


def test_chunk_turns_overlaps_adjacent_chunks() -> None:
    # Each turn is ~53 tokens; target_tokens=300 fits ~5 per chunk, and overlap_ratio=0.3 gives an
    # overlap budget (~90 tokens) comfortably large enough to carry at least one whole turn over.
    turns = [Turn("user", f"turn {i} " * 30) for i in range(15)]
    chunks = chunk_turns(turns, target_tokens=300, overlap_ratio=0.3)
    assert len(chunks) >= 2
    rendered = [f"User: {turn.text}" for turn in turns]
    # The tail of one chunk reappears at the head of the next (turn-aligned overlap).
    assert any(
        any(text in chunks[i].text and text in chunks[i + 1].text for text in rendered)
        for i in range(len(chunks) - 1)
    )


def test_chunk_turns_of_empty_input_is_empty() -> None:
    assert chunk_turns([]) == []


def test_a_single_oversized_turn_still_becomes_its_own_chunk() -> None:
    """A turn larger than target_tokens must not cause an infinite loop or an empty chunk."""
    turns = [Turn("user", "word " * 5000)]
    chunks = chunk_turns(turns, target_tokens=100)
    assert len(chunks) == 1
    assert chunks[0].turn_count == 1
