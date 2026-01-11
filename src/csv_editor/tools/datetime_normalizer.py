"""Date/time normalization tools for standardizing date formats."""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import pytz
from dateutil import parser as dateutil_parser
from fastmcp import Context

from ..models.csv_session import get_session_manager
from ..models.data_models import OperationType

logger = logging.getLogger(__name__)

# Common date format patterns for auto-detection hints
COMMON_FORMATS = [
    "%Y-%m-%d",  # 2024-01-15
    "%d/%m/%Y",  # 15/01/2024
    "%m/%d/%Y",  # 01/15/2024
    "%Y/%m/%d",  # 2024/01/15
    "%d-%m-%Y",  # 15-01-2024
    "%m-%d-%Y",  # 01-15-2024
    "%Y.%m.%d",  # 2024.01.15
    "%d.%m.%Y",  # 15.01.2024
    "%b %d, %Y",  # Jan 15, 2024
    "%B %d, %Y",  # January 15, 2024
    "%d %b %Y",  # 15 Jan 2024
    "%d %B %Y",  # 15 January 2024
    "%Y-%m-%dT%H:%M:%S",  # ISO format
    "%Y-%m-%dT%H:%M:%SZ",  # ISO format with Z
    "%Y-%m-%d %H:%M:%S",  # Datetime with space
    "%d/%m/%Y %H:%M:%S",  # DD/MM/YYYY with time
    "%m/%d/%Y %H:%M:%S",  # MM/DD/YYYY with time
]

# Formats that are day-first (DD/MM or DD-MM)
DAY_FIRST_FORMATS = {"%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y", "%d/%m/%Y %H:%M:%S"}

# Formats that are month-first (MM/DD or MM-DD)
MONTH_FIRST_FORMATS = {"%m/%d/%Y", "%m-%d-%Y", "%m/%d/%Y %H:%M:%S"}


def _is_ambiguous_date(value: str) -> bool:
    """
    Check if a date string is ambiguous (both day and month could be valid).

    A date like "01/02/2024" is ambiguous because it could be:
    - January 2, 2024 (MM/DD/YYYY)
    - February 1, 2024 (DD/MM/YYYY)

    Args:
        value: Date string to check

    Returns:
        True if the date is ambiguous
    """
    # Match patterns like XX/XX/YYYY or XX-XX-YYYY
    pattern = r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})(?:\s|$)"
    match = re.match(pattern, value.strip())

    if not match:
        return False

    first, second = int(match.group(1)), int(match.group(2))

    # Ambiguous if both first and second could be day or month
    # (both <= 12)
    return first <= 12 and second <= 12


def _parse_date_with_format_info(
    value: str,
    input_formats: Optional[List[str]] = None,
    day_first: bool = True,
) -> Tuple[Optional[datetime], Optional[str], float]:
    """
    Parse a date string and return the detected format and confidence.

    Args:
        value: String to parse
        input_formats: Optional list of expected formats to try first
        day_first: If True, prefer DD/MM format for ambiguous dates

    Returns:
        Tuple of (parsed_datetime, detected_format, confidence_score)
        Confidence: 1.0 = high (unambiguous), 0.7 = medium (ambiguous), 0.4 = low (fuzzy)
    """
    if pd.isna(value) or str(value).strip() == "":
        return None, None, 0.0

    value = str(value).strip()
    is_ambiguous = _is_ambiguous_date(value)

    # Try specified formats first
    if input_formats:
        for fmt in input_formats:
            try:
                parsed = datetime.strptime(value, fmt)
                confidence = 0.7 if is_ambiguous else 1.0
                return parsed, fmt, confidence
            except ValueError:
                continue

    # Determine format order based on day_first preference
    if day_first:
        ordered_formats = list(COMMON_FORMATS)  # DD/MM formats are earlier in list
    else:
        # Move month-first formats to the front
        ordered_formats = []
        for fmt in COMMON_FORMATS:
            if fmt in MONTH_FIRST_FORMATS:
                ordered_formats.insert(0, fmt)
            else:
                ordered_formats.append(fmt)

    # Try common formats
    for fmt in ordered_formats:
        try:
            parsed = datetime.strptime(value, fmt)
            confidence = 0.7 if is_ambiguous else 1.0
            return parsed, fmt, confidence
        except ValueError:
            continue

    # Fall back to dateutil parser (smart parsing)
    try:
        parsed = dateutil_parser.parse(value, dayfirst=day_first, fuzzy=True)
        return parsed, "dateutil", 0.4  # Lower confidence for fuzzy parsing
    except (ValueError, TypeError):
        return None, None, 0.0


def _parse_date(value: str, input_formats: Optional[List[str]] = None) -> Optional[datetime]:
    """
    Parse a date string into a datetime object.

    Args:
        value: String to parse
        input_formats: Optional list of expected formats to try first

    Returns:
        Parsed datetime or None if parsing failed
    """
    parsed, _, _ = _parse_date_with_format_info(value, input_formats)
    return parsed


def _format_datetime(
    dt: Optional[datetime],
    output_format: str = "iso8601",
    timezone: Optional[str] = None,
) -> Optional[str]:
    """
    Format a datetime object to the specified output format.

    Args:
        dt: Datetime object to format
        output_format: Output format string or 'iso8601'
        timezone: Optional timezone to convert to

    Returns:
        Formatted datetime string or None
    """
    if dt is None:
        return None

    # Handle timezone conversion
    if timezone:
        try:
            tz = pytz.timezone(timezone)
            if dt.tzinfo is None:
                # Assume UTC if no timezone
                dt = pytz.utc.localize(dt)
            dt = dt.astimezone(tz)
        except Exception as e:
            logger.warning(f"Timezone conversion failed: {e}")

    # Format output
    if output_format == "iso8601":
        # ISO 8601 format with optional timezone
        if dt.tzinfo is not None:
            return dt.isoformat()
        return dt.strftime("%Y-%m-%dT%H:%M:%S")
    elif output_format == "date_only":
        return dt.strftime("%Y-%m-%d")
    elif output_format == "time_only":
        return dt.strftime("%H:%M:%S")
    else:
        # Custom format string
        try:
            return dt.strftime(output_format)
        except ValueError:
            return dt.isoformat()


def _detect_dominant_format(format_counts: Dict[str, int]) -> Optional[str]:
    """
    Detect the dominant date format from format distribution.

    Args:
        format_counts: Dictionary of format -> count

    Returns:
        The dominant format string, or None if no clear winner
    """
    if not format_counts:
        return None

    # Get the most common format
    sorted_formats = sorted(format_counts.items(), key=lambda x: x[1], reverse=True)
    if len(sorted_formats) == 0:
        return None

    top_format, top_count = sorted_formats[0]
    total = sum(format_counts.values())

    # Dominant if > 50% of values use this format
    if top_count / total > 0.5:
        return top_format

    return None


def _get_format_display_name(fmt: str) -> str:
    """Get a human-readable format name."""
    format_names = {
        "%Y-%m-%d": "YYYY-MM-DD (ISO)",
        "%d/%m/%Y": "DD/MM/YYYY",
        "%m/%d/%Y": "MM/DD/YYYY",
        "%Y/%m/%d": "YYYY/MM/DD",
        "%d-%m-%Y": "DD-MM-YYYY",
        "%m-%d-%Y": "MM-DD-YYYY",
        "%b %d, %Y": "Mon DD, YYYY",
        "%B %d, %Y": "Month DD, YYYY",
        "dateutil": "Smart parsing",
    }
    return format_names.get(fmt, fmt)


async def normalize_datetime(
    session_id: str,
    columns: List[str],
    input_formats: Optional[List[str]] = None,
    output_format: str = "iso8601",
    timezone: Optional[str] = None,
    detect_per_row: bool = True,
    min_confidence: float = 0.0,
    return_format_stats: bool = True,
    ambiguous_date_handling: str = "day_first",
    use_dominant_format: bool = False,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """
    Parse and normalize date/time values to a consistent format.

    Args:
        session_id: Session identifier
        columns: List of column names containing date/time values
        input_formats: Optional list of expected input formats to try first
            (e.g., ["%d/%m/%Y", "%Y-%m-%d"]). Auto-detect if not specified.
        output_format: Output format:
            - 'iso8601': ISO 8601 format (default) - 2024-01-15T14:30:00
            - 'date_only': Just date - 2024-01-15
            - 'time_only': Just time - 14:30:00
            - Custom strftime format (e.g., "%Y/%m/%d")
        timezone: Target timezone (e.g., "Asia/Singapore", "UTC", "US/Eastern")
        detect_per_row: Enable per-row format detection (default True)
        min_confidence: Minimum confidence score to accept parse (0-1)
        return_format_stats: Return format distribution and confidence stats
        ambiguous_date_handling: How to handle ambiguous dates:
            - 'day_first': Interpret 01/02/2024 as Feb 1 (DD/MM)
            - 'month_first': Interpret 01/02/2024 as Jan 2 (MM/DD)
        use_dominant_format: Use dominant format for ambiguous dates
        ctx: FastMCP context

    Returns:
        Dict with success status and normalization statistics
    """
    try:
        manager = get_session_manager()
        session = manager.get_session(session_id)

        if not session or session.df is None:
            return {"success": False, "error": "Invalid session or no data loaded"}

        df = session.df

        # Validate columns exist
        missing_cols = [col for col in columns if col not in df.columns]
        if missing_cols:
            return {"success": False, "error": f"Columns not found: {missing_cols}"}

        # Validate timezone if specified
        if timezone:
            try:
                pytz.timezone(timezone)
            except pytz.exceptions.UnknownTimeZoneError:
                return {"success": False, "error": f"Unknown timezone: {timezone}"}

        # Determine day_first preference
        day_first = ambiguous_date_handling == "day_first"

        # Track statistics
        stats: Dict[str, Dict[str, Any]] = {}
        total_parsed = 0
        total_failed = 0

        for col in columns:
            original_values = df[col].astype(str).tolist()
            parsed_values = []
            parse_failures = []
            ambiguous_dates = []
            format_counts: Dict[str, int] = defaultdict(int)
            confidence_breakdown = {"high": 0, "medium": 0, "low": 0}

            # First pass: detect formats and identify dominant format
            if use_dominant_format:
                for value in original_values:
                    _, fmt, confidence = _parse_date_with_format_info(
                        value, input_formats, day_first
                    )
                    if fmt and confidence >= 0.8:
                        format_counts[fmt] += 1

                dominant_format = _detect_dominant_format(dict(format_counts))
                if dominant_format:
                    day_first = dominant_format in DAY_FIRST_FORMATS
                # Reset for actual parsing
                format_counts = defaultdict(int)

            # Main parsing pass
            for i, value in enumerate(original_values):
                if pd.isna(value) or str(value).strip() == "" or value == "nan":
                    parsed_values.append(None)
                    continue

                parsed, fmt, confidence = _parse_date_with_format_info(
                    value, input_formats, day_first
                )

                if parsed is not None and confidence >= min_confidence:
                    formatted = _format_datetime(parsed, output_format, timezone)
                    parsed_values.append(formatted)
                    total_parsed += 1

                    if fmt:
                        format_counts[fmt] += 1

                    # Track confidence
                    if confidence >= 0.9:
                        confidence_breakdown["high"] += 1
                    elif confidence >= 0.6:
                        confidence_breakdown["medium"] += 1
                    else:
                        confidence_breakdown["low"] += 1

                    # Track ambiguous dates
                    if _is_ambiguous_date(value):
                        ambiguous_dates.append({
                            "row": i,
                            "value": value,
                            "parsed_as": formatted,
                            "confidence": confidence,
                        })
                else:
                    # Keep original value if parsing failed or below confidence
                    parsed_values.append(value)
                    parse_failures.append({"row": i, "value": value})
                    total_failed += 1

            # Update DataFrame
            session.df[col] = parsed_values

            # Build format distribution with display names
            format_distribution = {
                _get_format_display_name(fmt): count
                for fmt, count in format_counts.items()
            }

            # Build statistics for this column
            col_stats: Dict[str, Any] = {
                "rows_processed": len(original_values),
                "successfully_parsed": len(original_values) - len(parse_failures),
                "parse_failures": len(parse_failures),
                "sample_before": original_values[:3],
                "sample_after": parsed_values[:3],
                "failed_samples": parse_failures[:5] if parse_failures else [],
            }

            if return_format_stats:
                col_stats["format_distribution"] = format_distribution
                col_stats["confidence_breakdown"] = confidence_breakdown
                col_stats["ambiguous_dates"] = ambiguous_dates[:10]  # Limit samples

                if use_dominant_format and format_counts:
                    dominant = _detect_dominant_format(dict(format_counts))
                    if dominant:
                        col_stats["dominant_format"] = _get_format_display_name(dominant)

            stats[col] = col_stats

        # Record operation
        session.record_operation(
            OperationType.TRANSFORM,
            {
                "tool": "normalize_datetime",
                "columns": columns,
                "output_format": output_format,
                "timezone": timezone,
                "detect_per_row": detect_per_row,
                "total_parsed": total_parsed,
                "total_failed": total_failed,
            },
        )

        if ctx:
            await ctx.info(
                f"DateTime normalization complete: {total_parsed} parsed, {total_failed} failures"
            )

        return {
            "success": True,
            "columns_processed": columns,
            "output_format": output_format,
            "timezone": timezone,
            "total_parsed": total_parsed,
            "total_failed": total_failed,
            "column_stats": stats,
        }

    except Exception as e:
        logger.error(f"Error normalizing datetime: {e!s}")
        return {"success": False, "error": str(e)}
