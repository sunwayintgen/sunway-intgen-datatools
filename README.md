# Sunway IntGen DataTools - Enterprise Data Cleaning via MCP

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org/)
[![MCP](https://img.shields.io/badge/MCP-Compatible-green)](https://modelcontextprotocol.io/)
[![License](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)
[![FastMCP](https://img.shields.io/badge/Built%20with-FastMCP-purple)](https://github.com/jlowin/fastmcp)
[![IIE 2.0](https://img.shields.io/badge/Sunway%20IntGen-IIE%202.0-orange)](https://sunway.com.my)

**Sunway IntGen DataTools** is an enterprise-grade MCP server for comprehensive data cleaning and validation. Built for the Sunway IntGen IIE 2.0 platform, it provides AI assistants with powerful tools to clean, validate, and transform data for ingestion workflows.

> Fork of [CSV Editor MCP](https://github.com/santoshray02/csv-editor) with 5 additional data cleaning tools.

## 🎯 Target Industries

- **Healthcare**: Patient records, clinical data, medical forms
- **Retail/E-commerce**: Orders, products, customer data, addresses
- **Manufacturing/Logistics**: Production data, serial numbers, timestamps

## ⚡ Demo Goals

| Goal | How We Deliver |
|------|---------------|
| "This saves us hours" | Automated text cleaning, date normalization, contact validation |
| "This catches things we miss" | Phone/email validation, duplicate detection, quality scoring |
| "This is enterprise-ready" | PDF reports, audit trail, undo/redo, session management |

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

## 📚 All Tools (40+)

### Original CSV Editor Tools

| Category | Tools |
|----------|-------|
| **I/O** | `load_csv`, `load_csv_from_url`, `load_csv_from_content`, `export_csv` |
| **Transform** | `filter_rows`, `sort_data`, `select_columns`, `rename_columns`, `add_column`, `remove_columns`, `update_column` |
| **Clean** | `fill_missing_values`, `remove_duplicates`, `change_column_type` |
| **Analyze** | `get_statistics`, `get_column_statistics`, `get_correlation_matrix`, `group_by_aggregate`, `get_value_counts`, `detect_outliers`, `profile_data` |
| **Validate** | `validate_schema`, `check_data_quality`, `find_anomalies` |
| **History** | `undo`, `redo`, `get_history`, `restore_to_operation`, `clear_history`, `export_history` |
| **Auto-Save** | `configure_auto_save`, `disable_auto_save`, `get_auto_save_status`, `trigger_manual_save` |

### 🆕 Sunway IntGen DataTools Additions

#### Tool 5: Text Cleaner (`clean_text`)

Clean and normalize text with 10 operations:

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
| `titlecase` | Capitalize Each Word |
| `strip` | Remove leading/trailing whitespace |
| `normalize_whitespace` | Collapse multiple spaces |
| `strip_html` | Remove HTML tags, decode entities |
| `normalize_unicode` | NFC normalization, remove zero-width chars |
| `expand_abbreviations` | St. → Street, Rd. → Road, etc. |
| `remove_special_chars` | Keep only alphanumeric + spaces |
| `regex_replace` | Custom pattern replacement |

#### Tool 6: Date/Time Normalizer (`normalize_datetime`)

Parse various date formats and output ISO 8601:

```python
normalize_datetime(
    session_id="...",
    columns=["dob", "admission_date"],
    output_format="iso8601",  # or "date_only", custom strftime
    timezone="Asia/Singapore",
)
```

**Supported input formats (auto-detected):**
- `2024-01-15`, `01/15/2024`, `15-01-2024`
- `Jan 15, 2024`, `January 15, 2024`
- `2024-01-15T14:30:00Z`

#### Tool 7: Contact Validator (`validate_contact`)

Validate phone numbers (global) and emails:

```python
validate_contact(
    session_id="...",
    phone_columns=["phone"],
    email_columns=["email"],
    phone_default_region="SG",  # or "US", "MY", etc.
    email_fix_typos=True,  # Corrects gmial.com → gmail.com
)
```

**Capabilities:**
- Phone: Google libphonenumber for global validation, E.164 formatting
- Email: RFC 5322 validation, common typo corrections

#### Tool 8: Address Parser (`parse_address`)

Extract structured components from addresses:

```python
parse_address(
    session_id="...",
    columns=["address"],
    country_hint="US",
    expand_abbreviations=True,
)
```

**Output columns:**
- `street_number`, `street_name`, `unit`
- `city`, `state`, `postal_code`, `country`

#### Tool 9: Report Generator (`generate_report`)

Generate data cleaning reports with quality scores:

```python
generate_report(
    session_id="...",
    format="pdf",  # or "html", "json"
    output_path="report.pdf",
)
```

**Report includes:**
- Executive summary with quality score (0-100)
- Before/after comparison
- Detailed quality metrics (completeness, consistency, validity)
- Sample changes

## 📊 Sample Demo Data

Three industry-specific dirty datasets included for demos:

| File | Industry | Issues Included |
|------|----------|-----------------|
| `samples/healthcare_dirty.csv` | Healthcare | Mixed date formats, phone formats, name inconsistencies, duplicates |
| `samples/retail_dirty.csv` | Retail | HTML in descriptions, price formats, messy addresses |
| `samples/manufacturing_dirty.csv` | Manufacturing | Timestamps, outliers, encoding issues, serial numbers |

## 💡 Demo Workflow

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

### New dependencies (in addition to CSV Editor)

| Package | Purpose |
|---------|---------|
| `phonenumbers` | Google libphonenumber for phone validation |
| `email-validator` | RFC 5322 email validation |
| `usaddress` | US address parsing (optional) |
| `reportlab` | PDF report generation |
| `jinja2` | HTML templating |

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
