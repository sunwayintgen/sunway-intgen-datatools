"""Date/time normalization tools for standardizing date formats."""

from typing import Any, Dict, List, Optional
import logging
from datetime import datetime

from dateutil import parser as dateutil_parser
from fastmcp import Context
import pandas as pd
import pytz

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


def _parse_date(value: str, input_formats: Optional[List[str]] = None) -> Optional[datetime]:
    """
    Parse a date string into a datetime object.

    Args:
        value: String to parse
        input_formats: Optional list of expected formats to try first

    Returns:
        Parsed datetime or None if parsing failed
    """
    if pd.isna(value) or str(value).strip() == "":
        return None

    value = str(value).strip()

    # Try specified formats first
    if input_formats:
        for fmt in input_formats:
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue

    # Try common formats
    for fmt in COMMON_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue

    # Fall back to dateutil parser (smart parsing)
    try:
        return dateutil_parser.parse(value, fuzzy=True)
    except (ValueError, TypeError):
        return None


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


async def normalize_datetime(
    session_id: str,
    columns: List[str],
    input_formats: Optional[List[str]] = None,
    output_format: str = "iso8601",
    timezone: Optional[str] = None,
    ctx: Context = None,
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

        # Track statistics
        stats: Dict[str, Dict[str, Any]] = {}
        total_parsed = 0
        total_failed = 0

        for col in columns:
            original_values = df[col].astype(str).tolist()
            parsed_values = []
            parse_failures = []

            for i, value in enumerate(original_values):
                parsed = _parse_date(value, input_formats)
                if parsed is not None:
                    formatted = _format_datetime(parsed, output_format, timezone)
                    parsed_values.append(formatted)
                    total_parsed += 1
                elif pd.isna(value) or str(value).strip() == "":
                    # Keep empty values as None
                    parsed_values.append(None)
                else:
                    # Keep original value if parsing failed
                    parsed_values.append(value)
                    parse_failures.append({"row": i, "value": value})
                    total_failed += 1

            # Update DataFrame
            session.df[col] = parsed_values

            # Build statistics for this column
            stats[col] = {
                "rows_processed": len(original_values),
                "successfully_parsed": len(original_values) - len(parse_failures),
                "parse_failures": len(parse_failures),
                "sample_before": original_values[:3],
                "sample_after": parsed_values[:3],
                "failed_samples": parse_failures[:5] if parse_failures else [],
            }

        # Record operation
        session.record_operation(
            OperationType.TRANSFORM,
            {
                "tool": "normalize_datetime",
                "columns": columns,
                "output_format": output_format,
                "timezone": timezone,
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
