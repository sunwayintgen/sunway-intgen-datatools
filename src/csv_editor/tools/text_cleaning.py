"""Text cleaning tools for data normalization."""

from typing import Any, Dict, List, Optional
import html
import logging
import re
import unicodedata

from fastmcp import Context
import pandas as pd

from ..models.csv_session import get_session_manager
from ..models.data_models import OperationType

logger = logging.getLogger(__name__)

# Default abbreviation mappings for address normalization
DEFAULT_ABBREVIATIONS: Dict[str, str] = {
    "St.": "Street",
    "St": "Street",
    "Rd.": "Road",
    "Rd": "Road",
    "Ave.": "Avenue",
    "Ave": "Avenue",
    "Blvd.": "Boulevard",
    "Blvd": "Boulevard",
    "Dr.": "Drive",
    "Dr": "Drive",
    "Ln.": "Lane",
    "Ln": "Lane",
    "Ct.": "Court",
    "Ct": "Court",
    "Apt.": "Apartment",
    "Apt": "Apartment",
    "Ste.": "Suite",
    "Ste": "Suite",
    "Fl.": "Floor",
    "Fl": "Floor",
    "Hwy.": "Highway",
    "Hwy": "Highway",
    "Pkwy.": "Parkway",
    "Pkwy": "Parkway",
    "Cir.": "Circle",
    "Cir": "Circle",
    "Pl.": "Place",
    "Pl": "Place",
}


def _lowercase(text: str) -> str:
    """Convert text to lowercase."""
    return text.lower()


def _uppercase(text: str) -> str:
    """Convert text to uppercase."""
    return text.upper()


def _titlecase(text: str) -> str:
    """Convert text to title case (capitalize each word)."""
    return text.title()


def _strip(text: str) -> str:
    """Remove leading/trailing whitespace."""
    return text.strip()


def _normalize_whitespace(text: str) -> str:
    """Collapse multiple whitespace characters to single space."""
    return re.sub(r"\s+", " ", text).strip()


def _strip_html(text: str) -> str:
    """Remove HTML tags and decode HTML entities."""
    # Remove HTML tags
    text = re.sub(r"<[^>]+>", "", text)
    # Decode HTML entities
    text = html.unescape(text)
    return text


def _normalize_unicode(text: str) -> str:
    """
    Normalize Unicode to NFC form and remove zero-width characters.

    NFC (Canonical Decomposition, followed by Canonical Composition) is the
    most common normalization form for text processing.
    """
    # NFC normalization
    text = unicodedata.normalize("NFC", text)
    # Remove zero-width characters
    zero_width_chars = "\u200b\u200c\u200d\ufeff\u00ad"
    for char in zero_width_chars:
        text = text.replace(char, "")
    return text


def _expand_abbreviations(text: str, abbreviations: Dict[str, str]) -> str:
    """
    Expand abbreviations in text.

    Uses word boundary matching to avoid partial replacements.
    """
    for abbrev, expansion in abbreviations.items():
        # Use word boundaries for matching
        pattern = r"\b" + re.escape(abbrev) + r"\b"
        text = re.sub(pattern, expansion, text)
    return text


def _remove_special_chars(text: str) -> str:
    """Keep only alphanumeric characters and spaces."""
    return re.sub(r"[^a-zA-Z0-9\s]", "", text)


def _regex_replace(text: str, pattern: str, replacement: str) -> str:
    """Apply custom regex pattern replacement."""
    return re.sub(pattern, replacement, text)


# Operation mapping
OPERATIONS = {
    "lowercase": _lowercase,
    "uppercase": _uppercase,
    "titlecase": _titlecase,
    "strip": _strip,
    "normalize_whitespace": _normalize_whitespace,
    "strip_html": _strip_html,
    "normalize_unicode": _normalize_unicode,
    "remove_special_chars": _remove_special_chars,
}


async def clean_text(
    session_id: str,
    columns: List[str],
    operations: List[str],
    abbreviations: Optional[Dict[str, str]] = None,
    custom_patterns: Optional[List[Dict[str, str]]] = None,
    ctx: Context = None,
) -> Dict[str, Any]:
    """
    Clean and normalize text in specified columns.

    Args:
        session_id: Session identifier
        columns: List of column names to clean
        operations: List of operations to apply in order:
            - lowercase: Convert to lowercase
            - uppercase: Convert to uppercase
            - titlecase: Capitalize first letter of each word
            - strip: Remove leading/trailing whitespace
            - normalize_whitespace: Collapse multiple spaces to single
            - strip_html: Remove HTML tags, decode entities
            - normalize_unicode: NFC normalization, remove zero-width chars
            - expand_abbreviations: Expand St. to Street, etc.
            - remove_special_chars: Keep only alphanumeric and spaces
            - regex_replace: Apply custom pattern (requires custom_patterns)
        abbreviations: Custom abbreviations mapping (extends defaults)
        custom_patterns: List of dicts with 'pattern' and 'replacement' keys
        ctx: FastMCP context

    Returns:
        Dict with success status and cleaning statistics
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

        # Validate operations
        valid_ops = set(OPERATIONS.keys()) | {"expand_abbreviations", "regex_replace"}
        invalid_ops = [op for op in operations if op not in valid_ops]
        if invalid_ops:
            return {
                "success": False,
                "error": f"Invalid operations: {invalid_ops}. Valid: {list(valid_ops)}",
            }

        # Merge abbreviations with defaults
        abbrev_map = DEFAULT_ABBREVIATIONS.copy()
        if abbreviations:
            abbrev_map.update(abbreviations)

        # Track statistics
        stats: Dict[str, Dict[str, Any]] = {}
        total_changes = 0

        for col in columns:
            original_values = df[col].astype(str).tolist()
            current_values = df[col].astype(str).copy()

            for operation in operations:
                if operation in OPERATIONS:
                    current_values = current_values.apply(OPERATIONS[operation])
                elif operation == "expand_abbreviations":
                    current_values = current_values.apply(
                        lambda x: _expand_abbreviations(x, abbrev_map)
                    )
                elif operation == "regex_replace":
                    if not custom_patterns:
                        return {
                            "success": False,
                            "error": "regex_replace requires custom_patterns",
                        }
                    for pattern_spec in custom_patterns:
                        pattern = pattern_spec.get("pattern", "")
                        replacement = pattern_spec.get("replacement", "")
                        current_values = current_values.apply(
                            lambda x, p=pattern, r=replacement: _regex_replace(x, p, r)
                        )

            # Update DataFrame
            session.df[col] = current_values

            # Calculate statistics
            new_values = current_values.tolist()
            changes = sum(
                1 for orig, new in zip(original_values, new_values) if orig != new
            )
            total_changes += changes

            stats[col] = {
                "rows_processed": len(original_values),
                "rows_changed": changes,
                "sample_before": original_values[:3],
                "sample_after": new_values[:3],
            }

        # Record operation
        session.record_operation(
            OperationType.TRANSFORM,
            {
                "tool": "clean_text",
                "columns": columns,
                "operations": operations,
                "total_changes": total_changes,
            },
        )

        if ctx:
            await ctx.info(
                f"Text cleaning complete: {total_changes} values modified across {len(columns)} columns"
            )

        return {
            "success": True,
            "columns_processed": columns,
            "operations_applied": operations,
            "total_changes": total_changes,
            "column_stats": stats,
        }

    except Exception as e:
        logger.error(f"Error cleaning text: {e!s}")
        return {"success": False, "error": str(e)}
