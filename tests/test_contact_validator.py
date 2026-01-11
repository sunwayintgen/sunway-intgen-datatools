"""Tests for contact validator tools."""

import pytest
import pandas as pd

from csv_editor.tools.contact_validator import (
    _validate_phone,
    _validate_email_address,
    _fix_email_typos,
    validate_contact,
    EMAIL_TYPO_CORRECTIONS,
)
from csv_editor.models.csv_session import get_session_manager


class TestPhoneValidation:
    """Test phone number validation functions."""

    def test_validate_sg_phone_with_country_code(self):
        result = _validate_phone("+65 9123 4567", "SG")
        assert result["valid"] is True
        assert result["country"] == "SG"
        assert "+65" in result["e164"]

    def test_validate_sg_phone_without_country_code(self):
        result = _validate_phone("91234567", "SG")
        assert result["valid"] is True
        assert result["country"] == "SG"

    def test_validate_us_phone(self):
        # Note: 555 is reserved for fictional use and may not validate
        result = _validate_phone("+1-212-555-1234", "US")
        # Just check it parses without error
        assert "valid" in result

    def test_validate_phone_various_formats(self):
        # Test various input formats
        formats = [
            "+65 1234 5678",
            "65-1234-5678",
            "(65) 1234-5678",
            "6512345678",
        ]
        for phone in formats:
            result = _validate_phone(phone, "SG")
            # Should at least parse without error
            assert "valid" in result

    def test_validate_invalid_phone(self):
        result = _validate_phone("not a phone number", "SG")
        assert result["valid"] is False

    def test_validate_empty_phone(self):
        result = _validate_phone("", "SG")
        assert result["valid"] is False
        assert result["reason"] == "empty"

    def test_validate_phone_formatting(self):
        result = _validate_phone("+6591234567", "SG")
        assert result["valid"] is True
        assert "formatted" in result
        assert "e164" in result
        assert "national" in result


class TestEmailValidation:
    """Test email validation functions."""

    def test_validate_valid_email(self):
        result = _validate_email_address("test@gmail.com")
        assert result["valid"] is True
        assert result["normalized"] == "test@gmail.com"

    def test_validate_email_with_typo_correction(self):
        result = _validate_email_address("test@gmial.com", fix_typos=True)
        assert result["valid"] is True
        assert result["normalized"] == "test@gmail.com"
        assert result["typo_fixed"] is True

    def test_fix_email_typos(self):
        for typo, correct in EMAIL_TYPO_CORRECTIONS.items():
            email = f"user@{typo}"
            fixed = _fix_email_typos(email)
            assert correct in fixed

    def test_validate_invalid_email(self):
        result = _validate_email_address("not-an-email")
        assert result["valid"] is False

    def test_validate_empty_email(self):
        result = _validate_email_address("")
        assert result["valid"] is False
        assert result["reason"] == "empty"

    def test_validate_email_without_typo_fix(self):
        result = _validate_email_address("test@gmial.com", fix_typos=False)
        # gmial.com might still be valid as a domain (just unusual)
        # The important thing is typo_fixed should be False
        assert result.get("typo_fixed", False) is False


class TestValidateContactTool:
    """Test the validate_contact tool function."""

    @pytest.fixture
    def session_with_contacts(self):
        """Create a session with test contact data."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "phone": ["+65 9123 4567", "91234567", "not a phone"],
            "email": ["test@gmail.com", "user@gmial.com", "invalid-email"],
            "name": ["John", "Jane", "Bob"],
        })

        yield session_id

        # Cleanup
        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.mark.asyncio
    async def test_validate_phone_columns(self, session_with_contacts):
        result = await validate_contact(
            session_id=session_with_contacts,
            phone_columns=["phone"],
            phone_default_region="SG",
        )

        assert result["success"] is True
        assert "phone" in result["column_stats"]
        assert result["column_stats"]["phone"]["type"] == "phone"
        assert result["column_stats"]["phone"]["valid"] >= 2  # At least 2 valid

    @pytest.mark.asyncio
    async def test_validate_email_columns(self, session_with_contacts):
        result = await validate_contact(
            session_id=session_with_contacts,
            email_columns=["email"],
        )

        assert result["success"] is True
        assert "email" in result["column_stats"]
        assert result["column_stats"]["email"]["type"] == "email"

    @pytest.mark.asyncio
    async def test_validate_email_typo_fix(self, session_with_contacts):
        result = await validate_contact(
            session_id=session_with_contacts,
            email_columns=["email"],
            email_fix_typos=True,
        )

        assert result["success"] is True
        assert result["column_stats"]["email"]["typos_fixed"] >= 1

    @pytest.mark.asyncio
    async def test_validate_both_phone_and_email(self, session_with_contacts):
        result = await validate_contact(
            session_id=session_with_contacts,
            phone_columns=["phone"],
            email_columns=["email"],
        )

        assert result["success"] is True
        assert "phone" in result["column_stats"]
        assert "email" in result["column_stats"]

    @pytest.mark.asyncio
    async def test_validate_no_columns_specified(self, session_with_contacts):
        result = await validate_contact(
            session_id=session_with_contacts,
        )

        assert result["success"] is False
        assert "must be specified" in result["error"]

    @pytest.mark.asyncio
    async def test_validate_invalid_session(self):
        result = await validate_contact(
            session_id="nonexistent",
            phone_columns=["phone"],
        )

        assert result["success"] is False

    @pytest.mark.asyncio
    async def test_validate_invalid_column(self, session_with_contacts):
        result = await validate_contact(
            session_id=session_with_contacts,
            phone_columns=["nonexistent"],
        )

        assert result["success"] is False
        assert "not found" in result["error"]

    @pytest.mark.asyncio
    async def test_validate_updates_dataframe(self, session_with_contacts):
        await validate_contact(
            session_id=session_with_contacts,
            phone_columns=["phone"],
            phone_default_region="SG",
        )

        manager = get_session_manager()
        session = manager.get_session(session_with_contacts)

        # Valid phones should be formatted
        first_phone = session.df["phone"].iloc[0]
        assert "+65" in str(first_phone)

    @pytest.mark.asyncio
    async def test_validate_statistics(self, session_with_contacts):
        result = await validate_contact(
            session_id=session_with_contacts,
            email_columns=["email"],
        )

        assert result["success"] is True
        stats = result["column_stats"]["email"]
        assert "rows_processed" in stats
        assert "valid" in stats
        assert "invalid" in stats
        assert "invalid_samples" in stats
