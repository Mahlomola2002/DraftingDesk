"""Tests for template chunking and sanitisation."""

from app.templates_store.ingest import chunk_by_sections, sanitise


def test_chunking_and_sections():
    text = "# Introduction\nDear Mr Smith\n# Client Needs\nGrowth\n# Misc\nOther"
    sections = [c.section for c in chunk_by_sections(text)]
    assert sections == ["introduction", "needs", "other"]


def test_sanitise_masks_details():
    out = sanitise("Email a@b.com, invest R8.5m for Smith", ["Smith"])
    assert "a@b.com" not in out and "R8.5m" not in out and "Smith" not in out
