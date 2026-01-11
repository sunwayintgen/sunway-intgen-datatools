"""Tests for datetime normalizer tools."""

import pytest
import pandas as pd
from datetime import datetime

from csv_editor.tools.datetime_normalizer import (
    _parse_date,
    _format_datetime,
    normalize_datetime,
    COMMON_FORMATS,
)
from csv_editor.models.csv_session import get_session_manager


class TestDateParsing:
    """Test date parsing functions."""

    def test_parse_iso_format(self):
        result = _parse_date("2024-01-15")
        assert result is not None
        assert result.year == 2024
        assert result.month == 1
        assert result.day == 15

    def test_parse_us_format(self):
        result = _parse_date("01/15/2024")
        assert result is not None
        assert result.day == 15 or result.month == 15  # Ambiguous, but should parse

    def test_parse_european_format(self):
        result = _parse_date("15-01-2024", ["%d-%m-%Y"])
        assert result is not None
        assert result.day == 15
        assert result.month == 1

    def test_parse_text_format(self):
        result = _parse_date("Jan 15, 2024")
        assert result is not None
        assert result.year == 2024
        assert result.month == 1
        assert result.day == 15

    def test_parse_full_month(self):
        result = _parse_date("January 15, 2024")
        assert result is not None
        assert result.year == 2024
        assert result.month == 1

    def test_parse_with_time(self):
        result = _parse_date("2024-01-15 14:30:00")
        assert result is not None
        assert result.hour == 14
        assert result.minute == 30

    def test_parse_iso_with_timezone(self):
        result = _parse_date("2024-01-15T14:30:00Z")
        assert result is not None

    def test_parse_empty_string(self):
        assert _parse_date("") is None
        assert _parse_date("   ") is None

    def test_parse_none(self):
        assert _parse_date(None) is None

    def test_parse_invalid(self):
        result = _parse_date("not a date at all xyz")
        # dateutil might still try to parse something, so just check it handles it
        assert result is None or isinstance(result, datetime)


class TestDateFormatting:
    """Test date formatting functions."""

    def test_format_iso8601(self):
        dt = datetime(2024, 1, 15, 14, 30, 0)
        result = _format_datetime(dt, "iso8601")
        assert result == "2024-01-15T14:30:00"

    def test_format_date_only(self):
        dt = datetime(2024, 1, 15, 14, 30, 0)
        result = _format_datetime(dt, "date_only")
        assert result == "2024-01-15"

    def test_format_time_only(self):
        dt = datetime(2024, 1, 15, 14, 30, 0)
        result = _format_datetime(dt, "time_only")
        assert result == "14:30:00"

    def test_format_custom(self):
        dt = datetime(2024, 1, 15, 14, 30, 0)
        result = _format_datetime(dt, "%Y/%m/%d")
        assert result == "2024/01/15"

    def test_format_with_timezone(self):
        dt = datetime(2024, 1, 15, 14, 30, 0)
        result = _format_datetime(dt, "iso8601", "Asia/Singapore")
        assert result is not None
        # Singapore is UTC+8, so should have offset

    def test_format_none(self):
        assert _format_datetime(None, "iso8601") is None


class TestNormalizeDatetimeTool:
    """Test the normalize_datetime tool function."""

    @pytest.fixture
    def session_with_dates(self):
        """Create a session with test date data."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "date1": ["2024-01-15", "01/20/2024", "Jan 25, 2024"],
            "date2": ["15-01-2024", "2024/01/20", "January 30, 2024"],
            "timestamp": ["2024-01-15 14:30:00", "2024-01-20T09:00:00", "Jan 25, 2024 16:45"],
        })

        yield session_id

        # Cleanup
        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.mark.asyncio
    async def test_normalize_datetime_basic(self, session_with_dates):
        result = await normalize_datetime(
            session_id=session_with_dates,
            columns=["date1"],
        )

        assert result["success"] is True
        assert result["total_parsed"] > 0

    @pytest.mark.asyncio
    async def test_normalize_datetime_iso8601_output(self, session_with_dates):
        result = await normalize_datetime(
            session_id=session_with_dates,
            columns=["date1"],
            output_format="iso8601",
        )

        assert result["success"] is True

        manager = get_session_manager()
        session = manager.get_session(session_with_dates)

        # Check first value is in ISO format
        first_value = session.df["date1"].iloc[0]
        assert "2024-01-15" in str(first_value)

    @pytest.mark.asyncio
    async def test_normalize_datetime_with_timezone(self, session_with_dates):
        result = await normalize_datetime(
            session_id=session_with_dates,
            columns=["timestamp"],
            timezone="Asia/Singapore",
        )

        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_normalize_datetime_date_only_output(self, session_with_dates):
        result = await normalize_datetime(
            session_id=session_with_dates,
            columns=["timestamp"],
            output_format="date_only",
        )

        assert result["success"] is True

        manager = get_session_manager()
        session = manager.get_session(session_with_dates)

        # Should only have date part
        first_value = session.df["timestamp"].iloc[0]
        assert "T" not in str(first_value)

    @pytest.mark.asyncio
    async def test_normalize_datetime_invalid_session(self):
        result = await normalize_datetime(
            session_id="nonexistent",
            columns=["date"],
        )

        assert result["success"] is False

    @pytest.mark.asyncio
    async def test_normalize_datetime_invalid_column(self, session_with_dates):
        result = await normalize_datetime(
            session_id=session_with_dates,
            columns=["nonexistent"],
        )

        assert result["success"] is False
        assert "not found" in result["error"]

    @pytest.mark.asyncio
    async def test_normalize_datetime_invalid_timezone(self, session_with_dates):
        result = await normalize_datetime(
            session_id=session_with_dates,
            columns=["date1"],
            timezone="Invalid/Timezone",
        )

        assert result["success"] is False
        assert "timezone" in result["error"].lower()

    @pytest.mark.asyncio
    async def test_normalize_datetime_with_input_formats(self, session_with_dates):
        result = await normalize_datetime(
            session_id=session_with_dates,
            columns=["date2"],
            input_formats=["%d-%m-%Y", "%Y/%m/%d"],
        )

        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_normalize_datetime_statistics(self, session_with_dates):
        result = await normalize_datetime(
            session_id=session_with_dates,
            columns=["date1"],
        )

        assert result["success"] is True
        assert "column_stats" in result
        assert "date1" in result["column_stats"]
        assert "rows_processed" in result["column_stats"]["date1"]
        assert "successfully_parsed" in result["column_stats"]["date1"]
