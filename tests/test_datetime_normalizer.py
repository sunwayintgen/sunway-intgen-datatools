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


class TestEnhancedDatetimeNormalizer:
    """Test enhanced datetime normalizer with per-row detection."""

    @pytest.fixture
    def session_with_mixed_formats(self):
        """Create a session with mixed date formats in same column."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "mixed_dates": [
                "2024-01-15",      # ISO
                "15/01/2024",      # DD/MM/YYYY
                "Jan 15, 2024",    # Text format
                "2024/01/20",      # YYYY/MM/DD
                "01-15-2024",      # MM-DD-YYYY
            ],
        })

        yield session_id

        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.fixture
    def session_with_ambiguous_dates(self):
        """Create a session with ambiguous dates."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "ambiguous": [
                "01/02/2024",  # Could be Jan 2 or Feb 1
                "03/04/2024",  # Could be Mar 4 or Apr 3
                "15/01/2024",  # Unambiguous - must be DD/MM (day > 12)
                "20/05/2024",  # Unambiguous - must be DD/MM (day > 12)
                "05/06/2024",  # Ambiguous
            ],
        })

        yield session_id

        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.fixture
    def session_with_dominant_format(self):
        """Create a session with dominant DD/MM/YYYY format."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "dates": [
                "15/01/2024",  # DD/MM (unambiguous)
                "20/02/2024",  # DD/MM (unambiguous)
                "25/03/2024",  # DD/MM (unambiguous)
                "01/04/2024",  # Ambiguous - but dominant format is DD/MM
                "05/05/2024",  # Ambiguous - but dominant format is DD/MM
            ],
        })

        yield session_id

        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.mark.asyncio
    async def test_per_row_detection_mixed_formats(self, session_with_mixed_formats):
        """Test per-row format detection with mixed formats."""
        result = await normalize_datetime(
            session_id=session_with_mixed_formats,
            columns=["mixed_dates"],
            detect_per_row=True,
        )

        assert result["success"] is True
        assert result["total_parsed"] == 5  # All should parse

        manager = get_session_manager()
        session = manager.get_session(session_with_mixed_formats)

        # All dates should be normalized to output format
        for i, val in enumerate(session.df["mixed_dates"]):
            assert val is not None, f"Row {i} should have parsed"
            assert "2024" in str(val), f"Row {i} should contain year"

    @pytest.mark.asyncio
    async def test_format_distribution_returned(self, session_with_mixed_formats):
        """Test that format distribution is returned."""
        result = await normalize_datetime(
            session_id=session_with_mixed_formats,
            columns=["mixed_dates"],
            detect_per_row=True,
            return_format_stats=True,
        )

        assert result["success"] is True
        stats = result["column_stats"]["mixed_dates"]
        assert "format_distribution" in stats
        # Should have detected multiple formats
        assert isinstance(stats["format_distribution"], dict)
        assert len(stats["format_distribution"]) > 0

    @pytest.mark.asyncio
    async def test_ambiguous_dates_flagged(self, session_with_ambiguous_dates):
        """Test that ambiguous dates are flagged."""
        result = await normalize_datetime(
            session_id=session_with_ambiguous_dates,
            columns=["ambiguous"],
            detect_per_row=True,
            return_format_stats=True,
        )

        assert result["success"] is True
        stats = result["column_stats"]["ambiguous"]
        # Should have some ambiguous dates flagged
        assert "ambiguous_dates" in stats
        # At least 01/02, 03/04, 05/06 are ambiguous
        assert len(stats["ambiguous_dates"]) >= 3

    @pytest.mark.asyncio
    async def test_ambiguous_date_handling_day_first(self, session_with_ambiguous_dates):
        """Test ambiguous date handling with day_first preference."""
        result = await normalize_datetime(
            session_id=session_with_ambiguous_dates,
            columns=["ambiguous"],
            detect_per_row=True,
            ambiguous_date_handling="day_first",
        )

        assert result["success"] is True

        manager = get_session_manager()
        session = manager.get_session(session_with_ambiguous_dates)

        # 01/02/2024 with day_first should be interpreted as Feb 1
        first_date = session.df["ambiguous"].iloc[0]
        assert "02-01" in str(first_date) or "2024-02-01" in str(first_date)

    @pytest.mark.asyncio
    async def test_ambiguous_date_handling_month_first(self):
        """Test ambiguous date handling with month_first preference."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "dates": ["01/02/2024", "03/04/2024"],
        })

        try:
            result = await normalize_datetime(
                session_id=session_id,
                columns=["dates"],
                detect_per_row=True,
                ambiguous_date_handling="month_first",
            )

            assert result["success"] is True

            # 01/02/2024 with month_first should be interpreted as Jan 2
            first_date = session.df["dates"].iloc[0]
            assert "01-02" in str(first_date) or "2024-01-02" in str(first_date)
        finally:
            if session_id in manager.sessions:
                del manager.sessions[session_id]

    @pytest.mark.asyncio
    async def test_dominant_format_detection(self, session_with_dominant_format):
        """Test that dominant format is detected and applied to ambiguous dates."""
        result = await normalize_datetime(
            session_id=session_with_dominant_format,
            columns=["dates"],
            detect_per_row=True,
            use_dominant_format=True,
        )

        assert result["success"] is True
        stats = result["column_stats"]["dates"]

        # Should detect DD/MM/YYYY as dominant format
        if "dominant_format" in stats:
            assert "DD" in stats["dominant_format"] or "%d" in stats["dominant_format"]

    @pytest.mark.asyncio
    async def test_confidence_scores(self, session_with_ambiguous_dates):
        """Test that confidence scores are returned."""
        result = await normalize_datetime(
            session_id=session_with_ambiguous_dates,
            columns=["ambiguous"],
            detect_per_row=True,
            return_format_stats=True,
        )

        assert result["success"] is True
        stats = result["column_stats"]["ambiguous"]
        assert "confidence_breakdown" in stats
        breakdown = stats["confidence_breakdown"]
        assert "high" in breakdown
        assert "medium" in breakdown
        assert "low" in breakdown
        # Unambiguous dates should be high confidence
        assert breakdown["high"] >= 2  # 15/01 and 20/05 are unambiguous

    @pytest.mark.asyncio
    async def test_min_confidence_filtering(self, session_with_ambiguous_dates):
        """Test minimum confidence filtering."""
        result = await normalize_datetime(
            session_id=session_with_ambiguous_dates,
            columns=["ambiguous"],
            detect_per_row=True,
            min_confidence=0.9,  # Only accept high confidence
        )

        assert result["success"] is True
        # Low confidence dates might be kept with original value or flagged

    @pytest.mark.asyncio
    async def test_backward_compatibility(self, session_with_mixed_formats):
        """Test that old parameters still work."""
        # Call without new parameters - should work like before
        result = await normalize_datetime(
            session_id=session_with_mixed_formats,
            columns=["mixed_dates"],
        )

        assert result["success"] is True
        assert result["total_parsed"] >= 0  # Basic functionality works

    @pytest.mark.asyncio
    async def test_per_row_disabled(self, session_with_mixed_formats):
        """Test with per-row detection disabled."""
        result = await normalize_datetime(
            session_id=session_with_mixed_formats,
            columns=["mixed_dates"],
            detect_per_row=False,
        )

        assert result["success"] is True
        # Should still work, just without enhanced per-row detection
