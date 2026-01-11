"""Tests for address parser tools."""

import pytest
import pandas as pd

from csv_editor.tools.address_parser import (
    _expand_abbreviations,
    _extract_postal_code,
    _parse_address_fallback,
    _parse_single_address,
    parse_address,
    ADDRESS_ABBREVIATIONS,
    HAS_USADDRESS,
)
from csv_editor.models.csv_session import get_session_manager


class TestAddressHelpers:
    """Test address parsing helper functions."""

    def test_expand_abbreviations(self):
        text = "123 Main St. Apt. 4B"
        result = _expand_abbreviations(text, expand=True)
        assert "Street" in result
        assert "Apartment" in result

    def test_expand_abbreviations_disabled(self):
        text = "123 Main St. Apt. 4B"
        result = _expand_abbreviations(text, expand=False)
        assert result == text

    def test_extract_postal_code_us(self):
        result = _extract_postal_code("123 Main St, New York, NY 10001", "US")
        assert result == "10001"

    def test_extract_postal_code_us_zip_plus_4(self):
        result = _extract_postal_code("123 Main St, NY 10001-1234", "US")
        assert result == "10001-1234"

    def test_extract_postal_code_sg(self):
        result = _extract_postal_code("123 Orchard Road Singapore 238879", "SG")
        assert result == "238879"

    def test_extract_postal_code_uk(self):
        result = _extract_postal_code("10 Downing St, London SW1A 2AA", "UK")
        assert result is not None
        assert "SW1A" in result or "2AA" in result

    def test_extract_postal_code_auto_detect(self):
        # Should auto-detect US postal code
        result = _extract_postal_code("New York, NY 10001")
        assert result == "10001"


class TestAddressParsing:
    """Test address parsing functions."""

    def test_parse_us_address_fallback(self):
        result = _parse_address_fallback("123 Main Street, New York, NY 10001")
        assert result["postal_code"] == "10001"
        # Street name may or may not be extracted depending on parsing

    def test_parse_address_with_unit(self):
        result = _parse_address_fallback("456 Oak Ave Apt 12B, Los Angeles, CA 90001")
        assert result["unit"] is not None
        assert "12" in result["unit"]

    def test_parse_single_address_basic(self):
        result = _parse_single_address("123 Main Street, New York, NY 10001")
        assert result["postal_code"] == "10001"

    def test_parse_single_address_with_abbreviations(self):
        result = _parse_single_address("123 Main St. Apt. 4B", expand_abbreviations=True)
        # Abbreviations should be expanded in parsing
        assert result is not None

    def test_parse_single_address_empty(self):
        result = _parse_single_address("")
        assert all(v is None for v in result.values())

    def test_parse_single_address_with_country_hint(self):
        result = _parse_single_address("123 Main Street", country_hint="US")
        assert result["country"] == "US"


class TestParseAddressTool:
    """Test the parse_address tool function."""

    @pytest.fixture
    def session_with_addresses(self):
        """Create a session with test address data."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "address": [
                "123 Main St Apt 4B, New York, NY 10001",
                "456 Oak Road, Los Angeles CA 90001",
                "789 Pine Ave Suite 100, Chicago, IL 60601",
            ],
            "name": ["John", "Jane", "Bob"],
        })

        yield session_id

        # Cleanup
        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.mark.asyncio
    async def test_parse_address_basic(self, session_with_addresses):
        result = await parse_address(
            session_id=session_with_addresses,
            columns=["address"],
        )

        assert result["success"] is True
        assert result["total_parsed"] > 0

    @pytest.mark.asyncio
    async def test_parse_address_creates_columns(self, session_with_addresses):
        result = await parse_address(
            session_id=session_with_addresses,
            columns=["address"],
        )

        assert result["success"] is True

        manager = get_session_manager()
        session = manager.get_session(session_with_addresses)

        # Should have new columns
        assert "street_number" in session.df.columns or any(
            "street" in col.lower() for col in session.df.columns
        )

    @pytest.mark.asyncio
    async def test_parse_address_with_country_hint(self, session_with_addresses):
        result = await parse_address(
            session_id=session_with_addresses,
            columns=["address"],
            country_hint="US",
        )

        assert result["success"] is True
        assert result["country_hint"] == "US"

    @pytest.mark.asyncio
    async def test_parse_address_with_custom_output_columns(self, session_with_addresses):
        result = await parse_address(
            session_id=session_with_addresses,
            columns=["address"],
            output_columns={"postal_code": "zip_code"},
        )

        assert result["success"] is True

        manager = get_session_manager()
        session = manager.get_session(session_with_addresses)

        # Should use custom column name
        assert "zip_code" in session.df.columns

    @pytest.mark.asyncio
    async def test_parse_address_expand_abbreviations(self, session_with_addresses):
        result = await parse_address(
            session_id=session_with_addresses,
            columns=["address"],
            expand_abbreviations=True,
        )

        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_parse_address_invalid_session(self):
        result = await parse_address(
            session_id="nonexistent",
            columns=["address"],
        )

        assert result["success"] is False

    @pytest.mark.asyncio
    async def test_parse_address_invalid_column(self, session_with_addresses):
        result = await parse_address(
            session_id=session_with_addresses,
            columns=["nonexistent"],
        )

        assert result["success"] is False
        assert "not found" in result["error"]

    @pytest.mark.asyncio
    async def test_parse_address_statistics(self, session_with_addresses):
        result = await parse_address(
            session_id=session_with_addresses,
            columns=["address"],
        )

        assert result["success"] is True
        assert "column_stats" in result
        assert "address" in result["column_stats"]
        stats = result["column_stats"]["address"]
        assert "rows_processed" in stats
        assert "sample_input" in stats
        assert "sample_output" in stats

    @pytest.mark.asyncio
    async def test_parse_address_usaddress_availability(self, session_with_addresses):
        result = await parse_address(
            session_id=session_with_addresses,
            columns=["address"],
        )

        assert result["success"] is True
        assert "usaddress_available" in result
        assert result["usaddress_available"] == HAS_USADDRESS
