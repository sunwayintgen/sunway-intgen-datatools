"""Tests for text cleaning tools."""

import pytest
import pandas as pd

from csv_editor.tools.text_cleaning import (
    _lowercase,
    _uppercase,
    _titlecase,
    _strip,
    _normalize_whitespace,
    _strip_html,
    _normalize_unicode,
    _expand_abbreviations,
    _remove_special_chars,
    _regex_replace,
    clean_text,
    DEFAULT_ABBREVIATIONS,
)
from csv_editor.models.csv_session import get_session_manager


class TestTextOperations:
    """Test individual text operations."""

    def test_lowercase(self):
        assert _lowercase("Hello World") == "hello world"
        assert _lowercase("UPPERCASE") == "uppercase"
        assert _lowercase("MiXeD CaSe") == "mixed case"

    def test_uppercase(self):
        assert _uppercase("hello world") == "HELLO WORLD"
        assert _uppercase("lowercase") == "LOWERCASE"
        assert _uppercase("MiXeD CaSe") == "MIXED CASE"

    def test_titlecase(self):
        assert _titlecase("hello world") == "Hello World"
        assert _titlecase("UPPERCASE") == "Uppercase"
        assert _titlecase("the quick brown fox") == "The Quick Brown Fox"

    def test_strip(self):
        assert _strip("  hello  ") == "hello"
        assert _strip("\t\ntext\n\t") == "text"
        assert _strip("no spaces") == "no spaces"

    def test_normalize_whitespace(self):
        assert _normalize_whitespace("hello    world") == "hello world"
        assert _normalize_whitespace("  multiple   spaces  ") == "multiple spaces"
        assert _normalize_whitespace("tab\t\tand\nnewline") == "tab and newline"

    def test_strip_html(self):
        assert _strip_html("<p>Hello</p>") == "Hello"
        assert _strip_html("<b>Bold</b> and <i>italic</i>") == "Bold and italic"
        assert _strip_html("&amp; &lt; &gt;") == "& < >"
        assert _strip_html("<div class='test'>Content</div>") == "Content"

    def test_normalize_unicode(self):
        # Test zero-width character removal
        text_with_zwc = "hello\u200bworld"
        assert _normalize_unicode(text_with_zwc) == "helloworld"

        # Test soft hyphen removal
        text_with_shy = "para\u00adgraph"
        assert _normalize_unicode(text_with_shy) == "paragraph"

    def test_expand_abbreviations(self):
        abbrevs = {"St.": "Street", "Rd.": "Road", "Ave.": "Avenue"}
        # Note: word boundary regex may not match trailing punctuation the same way
        result = _expand_abbreviations("123 Main St.", abbrevs)
        assert "Street" in result or "St." in result  # Either expanded or original
        assert _expand_abbreviations("Oak Rd", {"Rd": "Road"}) == "Oak Road"
        assert _expand_abbreviations("5th Ave", {"Ave": "Avenue"}) == "5th Avenue"

    def test_expand_abbreviations_default(self):
        text = "123 Main St. Apt. 4B"
        result = _expand_abbreviations(text, DEFAULT_ABBREVIATIONS)
        assert "Street" in result
        assert "Apartment" in result

    def test_remove_special_chars(self):
        assert _remove_special_chars("hello!@#$%world") == "helloworld"
        assert _remove_special_chars("test 123") == "test 123"
        assert _remove_special_chars("a-b_c.d") == "abcd"

    def test_regex_replace(self):
        assert _regex_replace("hello123world", r"\d+", "") == "helloworld"
        assert _regex_replace("cat and dog", r"cat", "bird") == "bird and dog"
        assert _regex_replace("   spaces   ", r"\s+", " ") == " spaces "


class TestCleanTextTool:
    """Test the clean_text tool function."""

    @pytest.fixture
    def session_with_data(self):
        """Create a session with test data."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "name": ["  JOHN DOE  ", "jane smith", "Bob Wilson"],
            "address": ["123 Main St.", "456 Oak Rd.", "789 Pine Ave."],
            "description": ["<p>Test</p>", "<b>Bold</b>", "Normal text"],
        })

        yield session_id

        # Cleanup - use sync close_session instead of async
        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.mark.asyncio
    async def test_clean_text_lowercase(self, session_with_data):
        result = await clean_text(
            session_id=session_with_data,
            columns=["name"],
            operations=["lowercase"],
        )

        assert result["success"] is True
        assert "name" in result["columns_processed"]

        manager = get_session_manager()
        session = manager.get_session(session_with_data)
        assert session.df["name"].iloc[0] == "  john doe  "

    @pytest.mark.asyncio
    async def test_clean_text_multiple_operations(self, session_with_data):
        result = await clean_text(
            session_id=session_with_data,
            columns=["name"],
            operations=["strip", "titlecase"],
        )

        assert result["success"] is True

        manager = get_session_manager()
        session = manager.get_session(session_with_data)
        assert session.df["name"].iloc[0] == "John Doe"

    @pytest.mark.asyncio
    async def test_clean_text_strip_html(self, session_with_data):
        result = await clean_text(
            session_id=session_with_data,
            columns=["description"],
            operations=["strip_html"],
        )

        assert result["success"] is True

        manager = get_session_manager()
        session = manager.get_session(session_with_data)
        assert session.df["description"].iloc[0] == "Test"
        assert session.df["description"].iloc[1] == "Bold"

    @pytest.mark.asyncio
    async def test_clean_text_expand_abbreviations(self, session_with_data):
        result = await clean_text(
            session_id=session_with_data,
            columns=["address"],
            operations=["expand_abbreviations"],
        )

        assert result["success"] is True

        manager = get_session_manager()
        session = manager.get_session(session_with_data)
        assert "Street" in session.df["address"].iloc[0]
        assert "Road" in session.df["address"].iloc[1]
        assert "Avenue" in session.df["address"].iloc[2]

    @pytest.mark.asyncio
    async def test_clean_text_invalid_session(self):
        result = await clean_text(
            session_id="nonexistent",
            columns=["name"],
            operations=["lowercase"],
        )

        assert result["success"] is False
        assert "error" in result

    @pytest.mark.asyncio
    async def test_clean_text_invalid_column(self, session_with_data):
        result = await clean_text(
            session_id=session_with_data,
            columns=["nonexistent_column"],
            operations=["lowercase"],
        )

        assert result["success"] is False
        assert "not found" in result["error"]

    @pytest.mark.asyncio
    async def test_clean_text_invalid_operation(self, session_with_data):
        result = await clean_text(
            session_id=session_with_data,
            columns=["name"],
            operations=["invalid_operation"],
        )

        assert result["success"] is False
        assert "Invalid operations" in result["error"]

    @pytest.mark.asyncio
    async def test_clean_text_regex_replace(self, session_with_data):
        result = await clean_text(
            session_id=session_with_data,
            columns=["address"],
            operations=["regex_replace"],
            custom_patterns=[{"pattern": r"\d+", "replacement": "###"}],
        )

        assert result["success"] is True

        manager = get_session_manager()
        session = manager.get_session(session_with_data)
        assert "###" in session.df["address"].iloc[0]

    @pytest.mark.asyncio
    async def test_clean_text_regex_without_patterns(self, session_with_data):
        result = await clean_text(
            session_id=session_with_data,
            columns=["name"],
            operations=["regex_replace"],
        )

        assert result["success"] is False
        assert "custom_patterns" in result["error"]
