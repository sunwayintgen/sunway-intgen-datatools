# Sunway IntGen DataTools - Enterprise Data Cleaning via MCP

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org/)
[![MCP](https://img.shields.io/badge/MCP-Compatible-green)](https://modelcontextprotocol.io/)
[![License](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)
[![FastMCP](https://img.shields.io/badge/Built%20with-FastMCP-purple)](https://github.com/jlowin/fastmcp)
[![IIE 2.0](https://img.shields.io/badge/Sunway%20IntGen-IIE%202.0-orange)](https://sunway.com.my)

**Sunway IntGen DataTools** provides enterprise-grade data cleaning and validation via Model Context Protocol. Built for Sunway IntGen IIE 2.0 platform, it exposes 40+ MCP tools for CSV manipulation, data analysis, and specialized cleaning operations to AI assistants.

> Fork of [CSV Editor MCP](https://github.com/santoshray02/csv-editor) with 5 specialized data cleaning tools (text cleaning, date normalization, contact validation, address parsing, report generation).

## 🎯 Target Industries

- **Healthcare**: Patient records, clinical data, medical forms
- **Retail/E-commerce**: Orders, products, customer data, addresses
- **Manufacturing/Logistics**: Production data, serial numbers, timestamps

## ⚡ Capabilities

| Feature | Description |
|---------|-------------|
| **Automated Cleaning** | Text normalization, date parsing, contact validation, address extraction |
| **Data Quality** | Phone/email validation, duplicate detection, outlier identification, quality scoring |
| **Enterprise Features** | PDF/HTML/JSON reports, operation history, undo/redo, multi-session isolation |

## 🚀 Quick Start

### Installation

```bash
# Clone the repository
git clone https://github.com/sunwayintgen/sunway-intgen-datatools.git
cd sunway-intgen-datatools

# Install with uv (recommended)
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"

# Run the server
sunway-intgen-datatools
```

### Claude Desktop Configuration

Add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "sunway-intgen-datatools": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/sunwayintgen/sunway-intgen-datatools", "sunway-intgen-datatools"]
    }
  }
}
```

## 📚 Tool Catalog (43+ total)

### Core CSV Editor Tools (35 tools)

| Category | Tools |
|----------|-------|
| **I/O** | `load_csv`, `load_csv_from_url`, `load_csv_from_content`, `export_csv`, `get_session_info`, `list_sessions`, `close_session` |
| **Transform** | `filter_rows`, `sort_data`, `select_columns`, `rename_columns`, `add_column`, `remove_columns`, `change_column_type`, `fill_missing_values`, `remove_duplicates`, `update_column` |
| **Analyze** | `get_statistics`, `get_column_statistics`, `get_correlation_matrix`, `group_by_aggregate`, `get_value_counts`, `detect_outliers`, `profile_data` |
| **Validate** | `validate_schema`, `check_data_quality`, `find_anomalies` |
| **History** | `undo`, `redo`, `get_history`, `restore_to_operation`, `clear_history`, `export_history` |
| **Auto-Save** | `configure_auto_save`, `disable_auto_save`, `get_auto_save_status`, `trigger_manual_save` |

### Sunway IntGen DataTools Additions (8 specialized tools)

#### Tool 5: Text Cleaner (`clean_text`)

Normalizes text with 10 chainable operations:

```python
clean_text(
    session_id="...",
    columns=["name", "address"],
    operations=["strip", "titlecase", "normalize_whitespace", "expand_abbreviations"],
)
```

| Operation | Description |
|-----------|-------------|
| `lowercase` | Convert to lowercase |
| `uppercase` | Convert to uppercase |
| `titlecase` | Capitalize each word |
| `strip` | Remove leading/trailing whitespace |
| `normalize_whitespace` | Collapse multiple spaces to single space |
| `strip_html` | Remove HTML tags, decode entities |
| `normalize_unicode` | NFC normalization, remove zero-width chars |
| `expand_abbreviations` | Expand St. to Street, Rd. to Road, etc. |
| `remove_special_chars` | Keep only alphanumeric and spaces |
| `regex_replace` | Custom pattern replacement (with custom_patterns param) |

#### Tool 6: Date/Time Normalizer (`normalize_datetime`)

Parses various date formats and outputs ISO 8601 or custom format:

```python
normalize_datetime(
    session_id="...",
    columns=["dob", "admission_date"],
    output_format="iso8601",  # or "date_only", custom strftime
    timezone="Asia/Singapore",
)
```

**Supported input formats (auto-detected):**
- Numeric: `2024-01-15`, `01/15/2024`, `15-01-2024`
- Text: `Jan 15, 2024`, `January 15, 2024`
- ISO 8601: `2024-01-15T14:30:00Z` with timezone conversion

#### Tool 7: Contact Validator (`validate_contact`)

Validates phone numbers and emails with normalization and typo correction:

```python
validate_contact(
    session_id="...",
    phone_columns=["phone"],
    email_columns=["email"],
    phone_default_region="SG",  # or "US", "MY", etc.
    email_fix_typos=True,  # Corrects gmial.com to gmail.com, etc.
)
```

**Capabilities:**
- **Phone**: Google libphonenumber for global validation, E.164 format normalization
- **Email**: RFC 5322 validation, common domain typo corrections (1000+ patterns)

#### Tool 8: Address Parser (`parse_address`)

Extracts structured address components from unstructured text:

```python
parse_address(
    session_id="...",
    columns=["address"],
    country_hint="US",  # Improves parsing for regional formats
    expand_abbreviations=True,
)
```

**Output columns created:**
- `street_number`, `street_name`, `unit`
- `city`, `state`, `postal_code`, `country`

**Supported regions**: US, UK, Singapore, Malaysia (others parse with country_hint)

#### Tool 9: Report Generator (`generate_report`)

Generates data cleaning reports with quality metrics and operation history:

```python
generate_report(
    session_id="...",
    format="pdf",  # or "html", "json"
    output_path="report.pdf",
    include_samples=True,
    max_samples=10,
)
```

**Report contents:**
- Executive summary with quality score (0-100)
- Before/after data comparison
- Detailed quality metrics (completeness, consistency, validity)
- Sample rows showing transformations (configurable)
- Operation history audit trail

#### Tool 10: Fuzzy Duplicate Detector (`detect_fuzzy_duplicates`)

Identifies near-duplicate records using similarity algorithms with efficient blocking:

```python
detect_fuzzy_duplicates(
    session_id="...",
    match_columns=["name", "phone"],
    threshold=0.85,
    algorithm="jaro_winkler",  # or "levenshtein", "ratio"
    block_column="domain",  # Speed up: only compare within same domain
    action="flag",  # or "merge" to deduplicate
)
```

**Capabilities:**
- **Algorithms**: Jaro-Winkler (phonetic), Levenshtein (edit distance), Ratio (substring matching)
- **Blocking Strategy**: O(n) performance by restricting comparisons to groups with matching block_column values
- **Transitive Grouping**: Union-Find clustering groups all related duplicates together
- **Safety Limits**: max_comparisons prevents runaway comparisons on large datasets
- **Actions**: Flag duplicates for review or merge them with conflict resolution

#### Tool 11: Missing Value Analyzer (`analyze_missing_values`)

Detects missingness patterns (MCAR/MAR/MNAR) and provides imputation recommendations:

```python
analyze_missing_values(
    session_id="...",
    columns=["salary", "bonus"],  # or None for all columns
    include_correlations=True,  # Show columns missing together
)
```

**Pattern Detection:**
- **MCAR** (Missing Completely At Random): Random missingness, safe to handle
- **MAR** (Missing At Random): Missingness depends on other observed columns
- **MNAR** (Missing Not At Random): Missingness depends on unobserved value (biased)

**Output includes:**
- Pattern classification with plain English explanations
- Percentage missing and data type (numeric/categorical)
- Missingness correlation matrix (columns missing together)
- Per-column imputation recommendations (mean, median, forward-fill, etc.)

#### Tool 12: Enhanced DateTime Normalizer (`normalize_datetime` - enhanced)

Per-row format detection for mixed-format columns with confidence scoring:

```python
normalize_datetime(
    session_id="...",
    columns=["dob", "admission_date"],
    output_format="iso8601",
    day_first=None,  # Auto-detect from dominant format
)
```

**Enhanced capabilities:**
- **Per-Row Format Detection**: Handles columns with mixed date formats
- **Ambiguous Date Handling**: Detects day/month swaps (01/02/2024) and reports confidence
- **Dominant Format**: Analyzes all dates to find most common pattern
- **Confidence Scoring**: Reports high/medium/low confidence breakdowns
- **Format Distribution**: Shows statistics on detected formats

## 📊 Sample Demo Data

Three industry-specific datasets provided to demonstrate cleaning workflows:

| File | Industry | Data Issues |
|------|----------|-------------|
| `samples/healthcare_dirty.csv` | Healthcare | Mixed date formats, phone formats, name inconsistencies, duplicate records |
| `samples/retail_dirty.csv` | Retail | HTML in descriptions, inconsistent price formats, unstructured addresses |
| `samples/manufacturing_dirty.csv` | Manufacturing | Inconsistent timestamps, statistical outliers, encoding variations, serial numbers |

## 💡 Example Workflow

```python
# 1. Load dirty data
load_csv("samples/healthcare_dirty.csv")

# 2. Clean text
clean_text(columns=["name"], operations=["strip", "titlecase"])

# 3. Normalize dates
normalize_datetime(columns=["dob", "admission_date"])

# 4. Validate contacts
validate_contact(phone_columns=["phone"], email_columns=["email"])

# 5. Remove duplicates
remove_duplicates(subset=["name", "dob"])

# 6. Generate report
generate_report(format="pdf", output_path="cleaning_report.pdf")

# 7. Export clean data
export_csv(file_path="healthcare_clean.csv")
```

## 🧪 Testing

```bash
# Run all tests
pytest -v

# With coverage
pytest --cov=csv_editor --cov-report=html

# Run specific test file
pytest tests/test_text_cleaning.py -v
```

**Coverage target:** >= 80%

## 📦 Dependencies

### Core Data Processing
- `pandas>=2.2.3` - Data manipulation and CSV operations
- `numpy>=2.1.3` - Numerical operations
- `pyarrow>=17.0.0` - Parquet format support
- `python-dateutil>=2.9.0` - Date parsing utilities
- `pytz>=2024.2` - Timezone handling

### Sunway IntGen Specialized Tools
| Package | Purpose |
|---------|---------|
| `phonenumbers>=8.13.0` | Google libphonenumber for global phone validation |
| `email-validator>=2.0.0` | RFC 5322 email validation with typo detection |
| `usaddress>=0.5.10` | Structured address parsing |
| `reportlab>=4.0.0` | PDF report generation |
| `jinja2>=3.1.0` | HTML templating for reports |

### Infrastructure
- `fastmcp>=2.11.3` - Model Context Protocol framework
- `pydantic>=2.10.4` - Data validation and serialization
- `aiofiles>=24.1.0` - Async file I/O

## ⚙️ Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `CSV_MAX_FILE_SIZE` | 1GB | Maximum file size |
| `CSV_SESSION_TIMEOUT` | 3600s | Session timeout |
| `CSV_CHUNK_SIZE` | 10000 | Processing chunk size |

## 🔗 Links

- **Original**: [CSV Editor MCP](https://github.com/santoshray02/csv-editor)
- **Sunway IntGen**: [sunway.com.my](https://sunway.com.my)
- **MCP Protocol**: [modelcontextprotocol.io](https://modelcontextprotocol.io)

## 📄 License

MIT License - see [LICENSE](LICENSE) file

## 🙏 Credits

- Original CSV Editor by [Santosh Ray](https://github.com/santoshray02)
- Extended by Sunway IntGen for IIE 2.0

---

**Built for Sunway IntGen IIE 2.0** | Enterprise Data Cleaning Made Simple
