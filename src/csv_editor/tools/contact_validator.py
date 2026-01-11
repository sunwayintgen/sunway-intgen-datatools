"""Contact validation tools for phone numbers and email addresses."""

from typing import Any, Dict, List, Optional
import logging
import re

from fastmcp import Context
import pandas as pd
import phonenumbers
from phonenumbers import PhoneNumberFormat
from email_validator import validate_email, EmailNotValidError

from ..models.csv_session import get_session_manager
from ..models.data_models import OperationType

logger = logging.getLogger(__name__)

# Common email domain typos and corrections
EMAIL_TYPO_CORRECTIONS: Dict[str, str] = {
    "gmial.com": "gmail.com",
    "gmai.com": "gmail.com",
    "gamil.com": "gmail.com",
    "gnail.com": "gmail.com",
    "gmail.con": "gmail.com",
    "gmail.co": "gmail.com",
    "hotmal.com": "hotmail.com",
    "hotmai.com": "hotmail.com",
    "hotmail.con": "hotmail.com",
    "outlok.com": "outlook.com",
    "outloo.com": "outlook.com",
    "yahoo.con": "yahoo.com",
    "yaho.com": "yahoo.com",
    "yahooo.com": "yahoo.com",
    "icloud.con": "icloud.com",
    "icoud.com": "icloud.com",
}


def _validate_phone(
    value: str,
    default_region: str = "SG",
) -> Dict[str, Any]:
    """
    Validate and parse a phone number.

    Args:
        value: Phone number string to validate
        default_region: Default country code for parsing (e.g., "SG", "US", "MY")

    Returns:
        Dict with validation results
    """
    if pd.isna(value) or str(value).strip() == "":
        return {"valid": False, "original": value, "formatted": None, "reason": "empty"}

    value = str(value).strip()

    try:
        # Parse the phone number
        parsed = phonenumbers.parse(value, default_region)

        # Check if it's a valid number
        if not phonenumbers.is_valid_number(parsed):
            return {
                "valid": False,
                "original": value,
                "formatted": None,
                "reason": "invalid_number",
            }

        # Get country info
        country_code = phonenumbers.region_code_for_number(parsed)

        # Format to E.164 standard (international format)
        e164 = phonenumbers.format_number(parsed, PhoneNumberFormat.E164)
        international = phonenumbers.format_number(parsed, PhoneNumberFormat.INTERNATIONAL)
        national = phonenumbers.format_number(parsed, PhoneNumberFormat.NATIONAL)

        return {
            "valid": True,
            "original": value,
            "formatted": international,
            "e164": e164,
            "national": national,
            "country": country_code,
            "reason": None,
        }

    except phonenumbers.NumberParseException as e:
        return {
            "valid": False,
            "original": value,
            "formatted": None,
            "reason": str(e),
        }


def _fix_email_typos(email: str) -> str:
    """Fix common typos in email domain."""
    if "@" not in email:
        return email

    local, domain = email.rsplit("@", 1)
    domain_lower = domain.lower()

    if domain_lower in EMAIL_TYPO_CORRECTIONS:
        return f"{local}@{EMAIL_TYPO_CORRECTIONS[domain_lower]}"

    return email


def _validate_email_address(
    value: str,
    fix_typos: bool = True,
    check_deliverability: bool = False,
) -> Dict[str, Any]:
    """
    Validate an email address.

    Args:
        value: Email address to validate
        fix_typos: Whether to fix common domain typos
        check_deliverability: Whether to check MX records (requires network)

    Returns:
        Dict with validation results
    """
    if pd.isna(value) or str(value).strip() == "":
        return {"valid": False, "original": value, "normalized": None, "reason": "empty"}

    value = str(value).strip().lower()

    # Fix typos if enabled
    if fix_typos:
        corrected = _fix_email_typos(value)
        typo_fixed = corrected != value
        value = corrected
    else:
        typo_fixed = False

    try:
        # Validate the email
        email_info = validate_email(
            value,
            check_deliverability=check_deliverability,
        )

        return {
            "valid": True,
            "original": value,
            "normalized": email_info.normalized,
            "local_part": email_info.local_part,
            "domain": email_info.domain,
            "typo_fixed": typo_fixed,
            "reason": None,
        }

    except EmailNotValidError as e:
        return {
            "valid": False,
            "original": value,
            "normalized": None,
            "reason": str(e),
        }


async def validate_contact(
    session_id: str,
    phone_columns: Optional[List[str]] = None,
    email_columns: Optional[List[str]] = None,
    phone_default_region: str = "SG",
    email_fix_typos: bool = True,
    email_check_mx: bool = False,
    ctx: Context = None,
) -> Dict[str, Any]:
    """
    Validate and normalize phone numbers and email addresses.

    Args:
        session_id: Session identifier
        phone_columns: List of column names containing phone numbers
        email_columns: List of column names containing email addresses
        phone_default_region: Default country for phone parsing (e.g., "SG", "US", "MY")
        email_fix_typos: Whether to auto-correct common email domain typos
        email_check_mx: Whether to verify domain MX records (requires network)
        ctx: FastMCP context

    Returns:
        Dict with success status and validation statistics
    """
    try:
        manager = get_session_manager()
        session = manager.get_session(session_id)

        if not session or session.df is None:
            return {"success": False, "error": "Invalid session or no data loaded"}

        df = session.df

        # Check that at least one type of column is specified
        if not phone_columns and not email_columns:
            return {
                "success": False,
                "error": "At least one of phone_columns or email_columns must be specified",
            }

        # Validate columns exist
        all_columns = (phone_columns or []) + (email_columns or [])
        missing_cols = [col for col in all_columns if col not in df.columns]
        if missing_cols:
            return {"success": False, "error": f"Columns not found: {missing_cols}"}

        stats: Dict[str, Dict[str, Any]] = {}

        # Process phone columns
        if phone_columns:
            for col in phone_columns:
                original_values = df[col].astype(str).tolist()
                formatted_values = []
                valid_count = 0
                invalid_count = 0
                invalid_samples = []

                for i, value in enumerate(original_values):
                    result = _validate_phone(value, phone_default_region)
                    if result["valid"]:
                        formatted_values.append(result["formatted"])
                        valid_count += 1
                    else:
                        # Keep original value if invalid
                        formatted_values.append(value)
                        invalid_count += 1
                        if len(invalid_samples) < 5:
                            invalid_samples.append({
                                "row": i,
                                "value": value,
                                "reason": result["reason"],
                            })

                # Update DataFrame
                session.df[col] = formatted_values

                stats[col] = {
                    "type": "phone",
                    "rows_processed": len(original_values),
                    "valid": valid_count,
                    "invalid": invalid_count,
                    "sample_before": original_values[:3],
                    "sample_after": formatted_values[:3],
                    "invalid_samples": invalid_samples,
                }

        # Process email columns
        if email_columns:
            for col in email_columns:
                original_values = df[col].astype(str).tolist()
                normalized_values = []
                valid_count = 0
                invalid_count = 0
                typos_fixed = 0
                invalid_samples = []

                for i, value in enumerate(original_values):
                    result = _validate_email_address(
                        value,
                        fix_typos=email_fix_typos,
                        check_deliverability=email_check_mx,
                    )
                    if result["valid"]:
                        normalized_values.append(result["normalized"])
                        valid_count += 1
                        if result.get("typo_fixed"):
                            typos_fixed += 1
                    else:
                        # Keep original value if invalid
                        normalized_values.append(value)
                        invalid_count += 1
                        if len(invalid_samples) < 5:
                            invalid_samples.append({
                                "row": i,
                                "value": value,
                                "reason": result["reason"],
                            })

                # Update DataFrame
                session.df[col] = normalized_values

                stats[col] = {
                    "type": "email",
                    "rows_processed": len(original_values),
                    "valid": valid_count,
                    "invalid": invalid_count,
                    "typos_fixed": typos_fixed,
                    "sample_before": original_values[:3],
                    "sample_after": normalized_values[:3],
                    "invalid_samples": invalid_samples,
                }

        # Calculate totals
        total_valid = sum(s["valid"] for s in stats.values())
        total_invalid = sum(s["invalid"] for s in stats.values())

        # Record operation
        session.record_operation(
            OperationType.VALIDATE,
            {
                "tool": "validate_contact",
                "phone_columns": phone_columns,
                "email_columns": email_columns,
                "phone_default_region": phone_default_region,
                "total_valid": total_valid,
                "total_invalid": total_invalid,
            },
        )

        if ctx:
            await ctx.info(
                f"Contact validation complete: {total_valid} valid, {total_invalid} invalid"
            )

        return {
            "success": True,
            "phone_columns": phone_columns,
            "email_columns": email_columns,
            "phone_default_region": phone_default_region,
            "total_valid": total_valid,
            "total_invalid": total_invalid,
            "column_stats": stats,
        }

    except Exception as e:
        logger.error(f"Error validating contacts: {e!s}")
        return {"success": False, "error": str(e)}
