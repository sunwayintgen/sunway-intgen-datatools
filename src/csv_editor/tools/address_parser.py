"""Address parsing tools for extracting structured address components."""

from typing import Any, Dict, List, Optional
import logging
import re

from fastmcp import Context
import pandas as pd

from ..models.csv_session import get_session_manager
from ..models.data_models import OperationType

logger = logging.getLogger(__name__)

# Try to import usaddress for US address parsing
try:
    import usaddress

    HAS_USADDRESS = True
except ImportError:
    HAS_USADDRESS = False
    logger.warning("usaddress not installed. US address parsing will use fallback.")

# Address abbreviation expansions
ADDRESS_ABBREVIATIONS: Dict[str, str] = {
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
    "N.": "North",
    "N": "North",
    "S.": "South",
    "S": "South",
    "E.": "East",
    "E": "East",
    "W.": "West",
    "W": "West",
    "NE": "Northeast",
    "NW": "Northwest",
    "SE": "Southeast",
    "SW": "Southwest",
}

# Default output column names
DEFAULT_OUTPUT_COLUMNS = {
    "street_number": "street_number",
    "street_name": "street_name",
    "unit": "unit",
    "city": "city",
    "state": "state",
    "postal_code": "postal_code",
    "country": "country",
}

# Country-specific postal code patterns
POSTAL_PATTERNS = {
    "US": r"\b(\d{5}(-\d{4})?)\b",
    "SG": r"\b(\d{6})\b",
    "MY": r"\b(\d{5})\b",
    "UK": r"\b([A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2})\b",
    "CA": r"\b([A-Z]\d[A-Z]\s*\d[A-Z]\d)\b",
}


def _expand_abbreviations(text: str, expand: bool = True) -> str:
    """Expand address abbreviations in text."""
    if not expand:
        return text

    for abbrev, expansion in ADDRESS_ABBREVIATIONS.items():
        # Use word boundaries to avoid partial matches
        pattern = r"\b" + re.escape(abbrev) + r"\b"
        text = re.sub(pattern, expansion, text, flags=re.IGNORECASE)

    return text


def _extract_postal_code(
    text: str, country_hint: Optional[str] = None
) -> Optional[str]:
    """Extract postal code from address text."""
    patterns_to_try = []

    if country_hint and country_hint.upper() in POSTAL_PATTERNS:
        patterns_to_try.append(POSTAL_PATTERNS[country_hint.upper()])
    else:
        patterns_to_try.extend(POSTAL_PATTERNS.values())

    for pattern in patterns_to_try:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1).strip()

    return None


def _parse_address_usaddress(address: str) -> Dict[str, Optional[str]]:
    """Parse a US-style address using usaddress library."""
    try:
        parsed, addr_type = usaddress.tag(address)

        # Map usaddress tags to our standard fields
        result = {
            "street_number": parsed.get("AddressNumber"),
            "street_name": " ".join(
                filter(
                    None,
                    [
                        parsed.get("StreetNamePreDirectional"),
                        parsed.get("StreetNamePreModifier"),
                        parsed.get("StreetNamePreType"),
                        parsed.get("StreetName"),
                        parsed.get("StreetNamePostType"),
                        parsed.get("StreetNamePostDirectional"),
                    ],
                )
            )
            or None,
            "unit": " ".join(
                filter(
                    None,
                    [
                        parsed.get("OccupancyType"),
                        parsed.get("OccupancyIdentifier"),
                    ],
                )
            )
            or None,
            "city": parsed.get("PlaceName"),
            "state": parsed.get("StateName"),
            "postal_code": parsed.get("ZipCode"),
            "country": parsed.get("CountryName"),
        }

        return result

    except usaddress.RepeatedLabelError:
        # Fall back to regex parsing if usaddress fails
        return _parse_address_fallback(address)


def _parse_address_fallback(address: str) -> Dict[str, Optional[str]]:
    """
    Fallback address parser using regex patterns.

    Works with various address formats including US, UK, Singapore, Malaysia.
    """
    result = {
        "street_number": None,
        "street_name": None,
        "unit": None,
        "city": None,
        "state": None,
        "postal_code": None,
        "country": None,
    }

    # Clean the address
    address = address.strip()
    original_address = address

    # Extract postal code first
    result["postal_code"] = _extract_postal_code(address)

    # Extract unit/apartment
    unit_patterns = [
        r"(?:Apt\.?|Apartment|Unit|Suite|Ste\.?|#)\s*([A-Za-z0-9-]+)",
        r"(?:Floor|Fl\.?|Level)\s*(\d+)",
    ]
    for pattern in unit_patterns:
        match = re.search(pattern, address, re.IGNORECASE)
        if match:
            result["unit"] = match.group(1)
            address = re.sub(pattern, "", address, flags=re.IGNORECASE)
            break

    # Extract street number (at the start of address)
    street_num_match = re.match(r"^(\d+[A-Za-z]?)\s+", address)
    if street_num_match:
        result["street_number"] = street_num_match.group(1)
        address = address[street_num_match.end() :]

    # Common street suffixes
    street_suffixes = (
        "Street|St|Road|Rd|Avenue|Ave|Boulevard|Blvd|Drive|Dr|"
        "Lane|Ln|Court|Ct|Way|Place|Pl|Circle|Cir|Highway|Hwy|"
        "Parkway|Pkwy|Terrace|Crescent|Close|Rise|Walk|Row"
    )

    # Extract street name
    street_match = re.search(
        rf"([\w\s]+(?:{street_suffixes})\b\.?)", address, re.IGNORECASE
    )
    if street_match:
        result["street_name"] = street_match.group(1).strip()

    # Try to extract city/state from remaining parts
    # Split by commas
    parts = [p.strip() for p in original_address.split(",")]

    if len(parts) >= 3:
        # Assume format: Street, City, State/Postal
        if not result["city"]:
            result["city"] = parts[-2] if len(parts) > 1 else None
    elif len(parts) == 2:
        # Assume format: Street, City
        if not result["city"]:
            result["city"] = parts[-1]

    # Common country patterns
    country_patterns = [
        r"\b(United States|USA|US|U\.S\.A\.?)\b",
        r"\b(United Kingdom|UK|U\.K\.)\b",
        r"\b(Singapore|SG)\b",
        r"\b(Malaysia|MY)\b",
        r"\b(Australia|AU)\b",
        r"\b(Canada|CA)\b",
    ]
    for pattern in country_patterns:
        match = re.search(pattern, original_address, re.IGNORECASE)
        if match:
            result["country"] = match.group(1)
            break

    return result


def _parse_single_address(
    address: str,
    country_hint: Optional[str] = None,
    expand_abbreviations: bool = True,
) -> Dict[str, Optional[str]]:
    """Parse a single address string into components."""
    if pd.isna(address) or str(address).strip() == "":
        return {k: None for k in DEFAULT_OUTPUT_COLUMNS}

    address = str(address).strip()

    # Expand abbreviations if requested
    if expand_abbreviations:
        address = _expand_abbreviations(address)

    # Use usaddress for US addresses if available
    if HAS_USADDRESS and (country_hint is None or country_hint.upper() in ["US", "USA"]):
        result = _parse_address_usaddress(address)
    else:
        result = _parse_address_fallback(address)

    # Apply country hint if no country detected
    if result["country"] is None and country_hint:
        result["country"] = country_hint

    return result


async def parse_address(
    session_id: str,
    columns: List[str],
    output_columns: Optional[Dict[str, str]] = None,
    country_hint: Optional[str] = None,
    expand_abbreviations: bool = True,
    ctx: Context = None,
) -> Dict[str, Any]:
    """
    Parse unstructured addresses into structured components.

    Args:
        session_id: Session identifier
        columns: List of column names containing address strings
        output_columns: Optional mapping of component names to output column names.
            Default components: street_number, street_name, unit, city, state, postal_code, country
        country_hint: Hint for address format (e.g., "US", "SG", "MY", "UK")
        expand_abbreviations: Whether to expand abbreviations (St -> Street)
        ctx: FastMCP context

    Returns:
        Dict with success status and parsing statistics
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

        # Merge output column names with defaults
        out_cols = DEFAULT_OUTPUT_COLUMNS.copy()
        if output_columns:
            out_cols.update(output_columns)

        stats: Dict[str, Dict[str, Any]] = {}
        total_parsed = 0
        total_failed = 0

        for col in columns:
            original_values = df[col].astype(str).tolist()
            parsed_results = []

            for value in original_values:
                result = _parse_single_address(
                    value,
                    country_hint=country_hint,
                    expand_abbreviations=expand_abbreviations,
                )
                parsed_results.append(result)

                # Count as parsed if we got at least one component
                if any(v is not None for v in result.values()):
                    total_parsed += 1
                elif value.strip():
                    total_failed += 1

            # Add new columns for parsed components
            for component, col_name in out_cols.items():
                # Create unique column name if multiple source columns
                if len(columns) > 1:
                    new_col = f"{col}_{col_name}"
                else:
                    new_col = col_name

                session.df[new_col] = [r.get(component) for r in parsed_results]

            # Build statistics
            sample_results = parsed_results[:3]
            stats[col] = {
                "rows_processed": len(original_values),
                "parsed": total_parsed,
                "sample_input": original_values[:3],
                "sample_output": sample_results,
                "new_columns": list(out_cols.values())
                if len(columns) == 1
                else [f"{col}_{c}" for c in out_cols.values()],
            }

        # Record operation
        session.record_operation(
            OperationType.TRANSFORM,
            {
                "tool": "parse_address",
                "columns": columns,
                "country_hint": country_hint,
                "total_parsed": total_parsed,
                "total_failed": total_failed,
            },
        )

        if ctx:
            await ctx.info(
                f"Address parsing complete: {total_parsed} addresses parsed"
            )

        return {
            "success": True,
            "columns_processed": columns,
            "output_columns": out_cols,
            "country_hint": country_hint,
            "expand_abbreviations": expand_abbreviations,
            "total_parsed": total_parsed,
            "total_failed": total_failed,
            "column_stats": stats,
            "usaddress_available": HAS_USADDRESS,
        }

    except Exception as e:
        logger.error(f"Error parsing addresses: {e!s}")
        return {"success": False, "error": str(e)}
