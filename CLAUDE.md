# Sunway IntGen DataTools

## Quick Context

**Sunway IntGen DataTools** is an enterprise-grade MCP server for comprehensive data cleaning and validation. Built as a fork of CSV Editor MCP, extended with 8 specialized data cleaning tools (text cleaning, date normalization, contact validation, address parsing, report generation, fuzzy duplicate detection, missing value analysis, enhanced datetime handling). Deployed with FastMCP, Pandas, and specialized validation libraries (phonenumbers, email-validator, usaddress, reportlab, rapidfuzz). Targets healthcare, retail, and manufacturing industries for IIE 2.0 platform.

## Architecture

**Core Components:**
- **FastMCP Server** (`src/csv_editor/server.py`): Main MCP framework with 43+ tools across 10 categories
- **Session Management** (`src/csv_editor/models/`): Multi-user session isolation, auto-cleanup, TTL management
- **Tool Categories**: I/O operations, transformations, analytics, validation, auto-save, history, plus 8 Sunway-specific cleaning tools
- **Resources**: Dynamic CSV data (`csv://{session_id}/data`), schema (`csv://{session_id}/schema`), active sessions list
- **Prompts**: Analysis templates for CSV inspection and cleaning suggestions

**Dependency Stack:**
- **Data Processing**: pandas, numpy, pyarrow (Parquet support)
- **Validation**: phonenumbers (Google libphonenumber), email-validator (RFC 5322), usaddress (US address parsing), rapidfuzz (fuzzy matching)
- **Reporting**: reportlab (PDF), jinja2 (HTML templates)
- **DevOps**: uv (package manager), Ruff (linting), Black (formatting), mypy (strict type checking)

## Key Patterns

1. **Session-Based Operations**: Every tool operates on a session_id. Sessions store DataFrame state and operation history. Auto-expire after configurable TTL (default 1 hour).

2. **Async/Await Throughout**: All tools use `async def` with FastMCP Context integration for progress reporting and logging.

3. **Type Safety**: 100% type hints + Pydantic validation. Strict mypy enabled. All parameters validated before execution.

4. **Error Handling**: Structured error responses with actionable details. Input validation prevents directory traversal and CSV injection.

5. **Operation History**: All data mutations tracked in operation history. Supports undo/redo/restore_to_operation. Optional auto-save to disk.

## Constraints

**Do NOT:**
- Modify session_id generation logic (UUID-based, non-guessable)
- Hard-code file paths (use environment variables or temp directories)
- Process files > 1GB without chunking (default 10,000 rows per chunk)
- Store credentials in code (all secrets via env vars)
- Add blocking I/O to async tools

**Known Limitations:**
- Address parsing optimized for US/UK/Singapore/Malaysia formats (international addresses require country_hint)
- Email typo correction limited to 1000+ most common patterns
- PDF reports max 50 samples (performance constraint)
- Concurrent sessions capped at 100 (configurable via CSV_SESSION_LIMIT env var)
- Fuzzy duplicate detection max_comparisons prevents runaway on very large datasets without blocking
- Missing value analysis relies on available columns for MAR detection (scipy optional for advanced MCAR tests)

## Common Tasks

**Start the Server**
```bash
cd /Users/thr33pedals/Documents/Projects/sunway-intgen-datatools\ \(MCP\)
uv run datatools  # or: sunway-intgen-datatools
```

**Run Tests**
```bash
uv run pytest -v tests/
uv run pytest --cov=src/csv_editor --cov-report=html  # Coverage report in htmlcov/
```

**Format & Lint**
```bash
uv run black src/ tests/
uv run ruff check src/ tests/ --fix
uv run mypy src/
```

**Add New Tool**
1. Create implementation in `src/csv_editor/tools/your_tool.py`
2. Export function in `src/csv_editor/tools/__init__.py`
3. Register with `@mcp.tool` decorator in `src/csv_editor/server.py`
4. Add tests in `tests/test_your_tool.py`
5. Document in README.md under appropriate category

**Test New Tool Locally**
```bash
# Start server in one terminal
uv run datatools --transport stdio

# Or with Python script in another terminal
python -c "
import asyncio
from csv_editor.tools.your_tool import your_function
# Call function and print result
"
```

**Configure Claude Desktop**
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

## Environment Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `CSV_MAX_FILE_SIZE` | 1GB | Maximum file size in bytes |
| `CSV_SESSION_TIMEOUT` | 3600 | Session TTL in seconds |
| `CSV_CHUNK_SIZE` | 10000 | Rows per processing chunk |
| `CSV_SESSION_LIMIT` | 100 | Max concurrent sessions |
| `LOG_LEVEL` | INFO | Logging verbosity (DEBUG/INFO/WARNING/ERROR) |

## Directory Structure

```
sunway-intgen-datatools/
├── src/csv_editor/
│   ├── server.py                    # Main FastMCP server (10 tool sections)
│   ├── models/
│   │   ├── __init__.py
│   │   └── (session & operation models)
│   ├── tools/
│   │   ├── __init__.py
│   │   ├── io_operations.py         # load_csv, export_csv, session mgmt
│   │   ├── transformations.py       # filter, sort, rename, add/remove columns
│   │   ├── analytics.py             # statistics, correlation, group-by, outliers
│   │   ├── validation.py            # schema validation, quality checks, anomalies
│   │   ├── auto_save_operations.py  # auto-save configuration
│   │   ├── history_operations.py    # undo/redo/restore
│   │   ├── text_cleaning.py         # 10 text operations (Sunway addition)
│   │   ├── datetime_normalizer.py   # ISO 8601 date parsing + enhanced per-row detection (Sunway addition)
│   │   ├── contact_validator.py     # Phone + email validation (Sunway addition)
│   │   ├── address_parser.py        # Address extraction (Sunway addition)
│   │   ├── report_generator.py      # PDF/HTML/JSON reports (Sunway addition)
│   │   ├── fuzzy_duplicates.py      # Jaro-Winkler/Levenshtein duplicate detection (Sunway addition)
│   │   └── missing_analyzer.py      # MCAR/MAR/MNAR pattern detection (Sunway addition)
│   └── utils/
│       ├── validators.py
│       └── (helper utilities)
├── tests/
│   ├── test_io_operations.py
│   ├── test_transformations.py
│   ├── (tool test files)
│   └── (all Sunway tool tests)
├── pyproject.toml                   # uv + hatchling config
├── README.md                        # User-facing documentation
├── ARCHITECTURE.md                  # Technical research doc
└── CLAUDE.md                        # This file
```

## Deployment Notes

**Docker**: Included Dockerfile available in repo root. Uses Python 3.10+ slim image.

**MCP Protocol**: Implements MCP 1.0 spec. Compatible with Claude Desktop, OpenAI SDK, LangChain, and any MCP-compatible client.

**Performance**: Processes 1GB CSV in ~30s with chunking. Memory footprint ~2-3x file size due to Pandas overhead.

## Testing Coverage

- **Unit Tests**: 80+ tests covering all tool categories
- **Integration Tests**: Session lifecycle, multi-tool workflows
- **Performance Tests**: Large file handling (100MB, 500MB, 1GB)
- **Target Coverage**: >= 80% (enforced by pytest config)

Run coverage report: `uv run pytest --cov=src/csv_editor --cov-report=html`

## Version & Release

- **Current Version**: 1.0.0
- **License**: MIT
- **Python Support**: 3.10+
- **Package Registry**: PyPI (sunway-intgen-datatools)
- **Repository**: https://github.com/sunwayintgen/sunway-intgen-datatools
- **Original Fork**: https://github.com/santoshray02/csv-editor
