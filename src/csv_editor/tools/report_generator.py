"""Report generation tools for data cleaning summary reports."""

from typing import Any, Dict, List, Optional
import json
import logging
import os
from datetime import datetime
from io import BytesIO
from pathlib import Path

from fastmcp import Context
import pandas as pd

from ..models.csv_session import get_session_manager
from ..models.data_models import OperationType

logger = logging.getLogger(__name__)

# Try to import PDF generation libraries
try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter, A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        SimpleDocTemplate,
        Paragraph,
        Spacer,
        Table,
        TableStyle,
        PageBreak,
    )

    HAS_REPORTLAB = True
except ImportError:
    HAS_REPORTLAB = False
    logger.warning("reportlab not installed. PDF generation will be unavailable.")

# Try to import HTML templating
try:
    from jinja2 import Environment, BaseLoader

    HAS_JINJA2 = True
except ImportError:
    HAS_JINJA2 = False
    logger.warning("jinja2 not installed. HTML generation will use fallback.")


# HTML Template for reports
HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ title }}</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            line-height: 1.6;
            color: #333;
            max-width: 1200px;
            margin: 0 auto;
            padding: 2rem;
            background: #f5f5f5;
        }
        .header {
            background: linear-gradient(135deg, #1a365d 0%, #2c5282 100%);
            color: white;
            padding: 2rem;
            border-radius: 12px;
            margin-bottom: 2rem;
        }
        .header h1 {
            font-size: 1.75rem;
            margin-bottom: 0.5rem;
        }
        .header .subtitle {
            opacity: 0.9;
            font-size: 0.9rem;
        }
        .section {
            background: white;
            padding: 1.5rem;
            border-radius: 8px;
            margin-bottom: 1.5rem;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }
        .section h2 {
            color: #1a365d;
            font-size: 1.25rem;
            margin-bottom: 1rem;
            padding-bottom: 0.5rem;
            border-bottom: 2px solid #e2e8f0;
        }
        .metrics-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 1rem;
            margin-bottom: 1rem;
        }
        .metric-card {
            background: #f8fafc;
            padding: 1rem;
            border-radius: 8px;
            text-align: center;
        }
        .metric-value {
            font-size: 2rem;
            font-weight: bold;
            color: #2c5282;
        }
        .metric-label {
            color: #64748b;
            font-size: 0.875rem;
        }
        .quality-score {
            font-size: 3rem;
            font-weight: bold;
        }
        .quality-excellent { color: #22c55e; }
        .quality-good { color: #84cc16; }
        .quality-fair { color: #eab308; }
        .quality-poor { color: #f97316; }
        .quality-critical { color: #ef4444; }
        table {
            width: 100%;
            border-collapse: collapse;
            margin-top: 1rem;
        }
        th, td {
            padding: 0.75rem;
            text-align: left;
            border-bottom: 1px solid #e2e8f0;
        }
        th {
            background: #f1f5f9;
            font-weight: 600;
            color: #1e293b;
        }
        tr:hover {
            background: #f8fafc;
        }
        .badge {
            display: inline-block;
            padding: 0.25rem 0.75rem;
            border-radius: 9999px;
            font-size: 0.75rem;
            font-weight: 500;
        }
        .badge-success { background: #dcfce7; color: #166534; }
        .badge-warning { background: #fef9c3; color: #854d0e; }
        .badge-error { background: #fee2e2; color: #991b1b; }
        .sample-row {
            font-family: monospace;
            font-size: 0.85rem;
            background: #f8fafc;
            padding: 0.25rem 0.5rem;
            border-radius: 4px;
        }
        .footer {
            text-align: center;
            color: #94a3b8;
            font-size: 0.875rem;
            margin-top: 2rem;
        }
        .footer a {
            color: #2c5282;
        }
    </style>
</head>
<body>
    <div class="header">
        <h1>{{ title }}</h1>
        <div class="subtitle">Generated on {{ generated_at }} | Sunway IntGen DataTools</div>
    </div>

    <div class="section">
        <h2>Executive Summary</h2>
        <div class="metrics-grid">
            <div class="metric-card">
                <div class="metric-value">{{ summary.total_rows }}</div>
                <div class="metric-label">Total Rows</div>
            </div>
            <div class="metric-card">
                <div class="metric-value">{{ summary.total_columns }}</div>
                <div class="metric-label">Total Columns</div>
            </div>
            <div class="metric-card">
                <div class="metric-value">{{ summary.operations_performed }}</div>
                <div class="metric-label">Operations</div>
            </div>
            <div class="metric-card">
                <div class="quality-score {{ quality_class }}">{{ quality_score }}%</div>
                <div class="metric-label">Quality Score</div>
            </div>
        </div>
    </div>

    <div class="section">
        <h2>Quality Metrics</h2>
        <table>
            <tr>
                <th>Metric</th>
                <th>Score</th>
                <th>Status</th>
            </tr>
            {% for metric in quality_metrics %}
            <tr>
                <td>{{ metric.name }}</td>
                <td>{{ metric.value }}%</td>
                <td><span class="badge {{ metric.badge_class }}">{{ metric.status }}</span></td>
            </tr>
            {% endfor %}
        </table>
    </div>

    {% if changes %}
    <div class="section">
        <h2>Data Changes</h2>
        <table>
            <tr>
                <th>Category</th>
                <th>Before</th>
                <th>After</th>
                <th>Change</th>
            </tr>
            {% for change in changes %}
            <tr>
                <td>{{ change.category }}</td>
                <td>{{ change.before }}</td>
                <td>{{ change.after }}</td>
                <td>{{ change.delta }}</td>
            </tr>
            {% endfor %}
        </table>
    </div>
    {% endif %}

    {% if samples %}
    <div class="section">
        <h2>Sample Changes</h2>
        {% for sample in samples %}
        <div style="margin-bottom: 1rem;">
            <strong>{{ sample.operation }}</strong> on <code>{{ sample.column }}</code>
            <table>
                <tr>
                    <th>Before</th>
                    <th>After</th>
                </tr>
                {% for row in sample.rows %}
                <tr>
                    <td class="sample-row">{{ row.before }}</td>
                    <td class="sample-row">{{ row.after }}</td>
                </tr>
                {% endfor %}
            </table>
        </div>
        {% endfor %}
    </div>
    {% endif %}

    <div class="footer">
        <p>Report generated by <a href="https://github.com/sunwayintgen/sunway-intgen-datatools">Sunway IntGen DataTools</a></p>
    </div>
</body>
</html>
"""


def _calculate_quality_score(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Calculate data quality metrics.

    Returns:
        Dict with quality metrics and overall score
    """
    total_cells = df.size
    total_rows = len(df)
    total_cols = len(df.columns)

    # Completeness: percentage of non-null values
    null_count = df.isnull().sum().sum()
    completeness = ((total_cells - null_count) / total_cells * 100) if total_cells > 0 else 100

    # Consistency: check for mixed types in columns
    consistency_issues = 0
    for col in df.columns:
        if df[col].dtype == "object":
            # Check if column has mixed numeric and text
            numeric_count = df[col].apply(lambda x: isinstance(x, (int, float))).sum()
            if 0 < numeric_count < len(df[col]):
                consistency_issues += 1
    consistency = ((total_cols - consistency_issues) / total_cols * 100) if total_cols > 0 else 100

    # Validity: estimate based on completeness and consistency
    validity = (completeness + consistency) / 2

    # Overall quality score
    overall_score = (completeness * 0.4 + consistency * 0.3 + validity * 0.3)

    return {
        "completeness": round(completeness, 1),
        "consistency": round(consistency, 1),
        "validity": round(validity, 1),
        "overall": round(overall_score, 1),
        "null_count": int(null_count),
        "total_cells": int(total_cells),
    }


def _get_quality_class(score: float) -> str:
    """Get CSS class for quality score."""
    if score >= 90:
        return "quality-excellent"
    elif score >= 75:
        return "quality-good"
    elif score >= 60:
        return "quality-fair"
    elif score >= 40:
        return "quality-poor"
    else:
        return "quality-critical"


def _get_metric_badge(score: float) -> tuple:
    """Get badge class and status text for a metric score."""
    if score >= 90:
        return ("badge-success", "Excellent")
    elif score >= 75:
        return ("badge-success", "Good")
    elif score >= 60:
        return ("badge-warning", "Fair")
    else:
        return ("badge-error", "Needs Attention")


def _generate_html_report(
    session_id: str,
    df: pd.DataFrame,
    history: List[Dict[str, Any]],
    quality: Dict[str, Any],
    include_samples: bool = True,
    max_samples: int = 10,
) -> str:
    """Generate HTML report."""
    if HAS_JINJA2:
        env = Environment(loader=BaseLoader())
        template = env.from_string(HTML_TEMPLATE)
    else:
        # Simple string replacement fallback
        return _generate_simple_html(session_id, df, quality)

    # Prepare template data
    quality_metrics = [
        {
            "name": "Completeness",
            "value": quality["completeness"],
            **dict(zip(["badge_class", "status"], _get_metric_badge(quality["completeness"]))),
        },
        {
            "name": "Consistency",
            "value": quality["consistency"],
            **dict(zip(["badge_class", "status"], _get_metric_badge(quality["consistency"]))),
        },
        {
            "name": "Validity",
            "value": quality["validity"],
            **dict(zip(["badge_class", "status"], _get_metric_badge(quality["validity"]))),
        },
    ]

    # Extract changes from history
    changes = []
    for op in history[-10:]:  # Last 10 operations
        params = op.get("parameters", {})
        if params.get("rows_before") is not None and params.get("rows_after") is not None:
            changes.append({
                "category": op.get("operation", "Unknown"),
                "before": params.get("rows_before", "-"),
                "after": params.get("rows_after", "-"),
                "delta": params.get("rows_after", 0) - params.get("rows_before", 0),
            })

    # Prepare sample changes (placeholder - would need actual before/after data)
    samples = []

    return template.render(
        title="Data Cleaning Report",
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        summary={
            "total_rows": len(df),
            "total_columns": len(df.columns),
            "operations_performed": len(history),
        },
        quality_score=quality["overall"],
        quality_class=_get_quality_class(quality["overall"]),
        quality_metrics=quality_metrics,
        changes=changes,
        samples=samples if include_samples else [],
    )


def _generate_simple_html(
    session_id: str,
    df: pd.DataFrame,
    quality: Dict[str, Any],
) -> str:
    """Generate simple HTML without Jinja2."""
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Data Cleaning Report</title>
        <style>body {{ font-family: sans-serif; padding: 2rem; }}</style>
    </head>
    <body>
        <h1>Data Cleaning Report</h1>
        <p>Session: {session_id}</p>
        <p>Generated: {datetime.now().isoformat()}</p>
        <h2>Summary</h2>
        <ul>
            <li>Rows: {len(df)}</li>
            <li>Columns: {len(df.columns)}</li>
            <li>Quality Score: {quality['overall']}%</li>
        </ul>
        <h2>Quality Metrics</h2>
        <ul>
            <li>Completeness: {quality['completeness']}%</li>
            <li>Consistency: {quality['consistency']}%</li>
            <li>Validity: {quality['validity']}%</li>
        </ul>
    </body>
    </html>
    """


def _generate_pdf_report(
    session_id: str,
    df: pd.DataFrame,
    history: List[Dict[str, Any]],
    quality: Dict[str, Any],
    output_path: str,
) -> bool:
    """Generate PDF report using ReportLab."""
    if not HAS_REPORTLAB:
        raise ImportError("reportlab is required for PDF generation")

    doc = SimpleDocTemplate(output_path, pagesize=letter)
    styles = getSampleStyleSheet()
    story = []

    # Title
    title_style = ParagraphStyle(
        "CustomTitle",
        parent=styles["Heading1"],
        fontSize=24,
        spaceAfter=30,
        textColor=colors.HexColor("#1a365d"),
    )
    story.append(Paragraph("Data Cleaning Report", title_style))
    story.append(Paragraph(f"Session: {session_id}", styles["Normal"]))
    story.append(Paragraph(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", styles["Normal"]))
    story.append(Spacer(1, 20))

    # Executive Summary
    story.append(Paragraph("Executive Summary", styles["Heading2"]))
    summary_data = [
        ["Metric", "Value"],
        ["Total Rows", str(len(df))],
        ["Total Columns", str(len(df.columns))],
        ["Operations Performed", str(len(history))],
        ["Quality Score", f"{quality['overall']}%"],
    ]
    summary_table = Table(summary_data, colWidths=[3 * inch, 2 * inch])
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a365d")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 12),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 12),
        ("BACKGROUND", (0, 1), (-1, -1), colors.beige),
        ("GRID", (0, 0), (-1, -1), 1, colors.black),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 20))

    # Quality Metrics
    story.append(Paragraph("Quality Metrics", styles["Heading2"]))
    quality_data = [
        ["Metric", "Score", "Status"],
        ["Completeness", f"{quality['completeness']}%", _get_metric_badge(quality["completeness"])[1]],
        ["Consistency", f"{quality['consistency']}%", _get_metric_badge(quality["consistency"])[1]],
        ["Validity", f"{quality['validity']}%", _get_metric_badge(quality["validity"])[1]],
    ]
    quality_table = Table(quality_data, colWidths=[2 * inch, 1.5 * inch, 1.5 * inch])
    quality_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a365d")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 1, colors.black),
    ]))
    story.append(quality_table)
    story.append(Spacer(1, 20))

    # Column info
    story.append(Paragraph("Column Summary", styles["Heading2"]))
    col_data = [["Column", "Type", "Non-Null", "Null"]]
    for col in df.columns[:20]:  # Limit to 20 columns
        non_null = df[col].notna().sum()
        null_count = df[col].isna().sum()
        col_data.append([col[:30], str(df[col].dtype), str(non_null), str(null_count)])

    col_table = Table(col_data, colWidths=[2.5 * inch, 1.5 * inch, 1 * inch, 1 * inch])
    col_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a365d")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 1, colors.black),
    ]))
    story.append(col_table)

    # Footer
    story.append(Spacer(1, 40))
    story.append(Paragraph(
        "Report generated by Sunway IntGen DataTools",
        ParagraphStyle("Footer", parent=styles["Normal"], textColor=colors.grey, fontSize=8),
    ))

    doc.build(story)
    return True


def _generate_json_report(
    session_id: str,
    df: pd.DataFrame,
    history: List[Dict[str, Any]],
    quality: Dict[str, Any],
) -> Dict[str, Any]:
    """Generate JSON report structure."""
    return {
        "report_type": "data_cleaning_report",
        "version": "1.0",
        "generated_at": datetime.now().isoformat(),
        "session_id": session_id,
        "summary": {
            "total_rows": len(df),
            "total_columns": len(df.columns),
            "columns": df.columns.tolist(),
            "operations_performed": len(history),
        },
        "quality_metrics": {
            "completeness": quality["completeness"],
            "consistency": quality["consistency"],
            "validity": quality["validity"],
            "overall_score": quality["overall"],
        },
        "data_profile": {
            "null_count": quality["null_count"],
            "total_cells": quality["total_cells"],
            "column_types": {col: str(dtype) for col, dtype in df.dtypes.items()},
        },
        "operations_history": history[-50:],  # Last 50 operations
    }


async def generate_report(
    session_id: str,
    format: str = "pdf",
    output_path: Optional[str] = None,
    include_samples: bool = True,
    max_samples: int = 10,
    ctx: Context = None,
) -> Dict[str, Any]:
    """
    Generate a data cleaning report.

    Args:
        session_id: Session identifier
        format: Output format: 'pdf', 'html', or 'json'
        output_path: Path to save the report (auto-generated if not specified)
        include_samples: Whether to include sample before/after data
        max_samples: Maximum number of samples per operation
        ctx: FastMCP context

    Returns:
        Dict with success status and report path/content
    """
    try:
        manager = get_session_manager()
        session = manager.get_session(session_id)

        if not session or session.df is None:
            return {"success": False, "error": "Invalid session or no data loaded"}

        df = session.df
        format = format.lower()

        if format not in ["pdf", "html", "json"]:
            return {"success": False, "error": f"Invalid format: {format}. Use 'pdf', 'html', or 'json'"}

        if format == "pdf" and not HAS_REPORTLAB:
            return {"success": False, "error": "reportlab is not installed. Cannot generate PDF."}

        # Get operation history
        history = []
        if hasattr(session, "history_manager") and session.history_manager:
            history = [
                {
                    "operation": op.operation_type.value if hasattr(op.operation_type, "value") else str(op.operation_type),
                    "parameters": op.parameters,
                    "timestamp": op.timestamp.isoformat() if hasattr(op, "timestamp") else None,
                }
                for op in session.history_manager.get_history()
            ]

        # Calculate quality score
        quality = _calculate_quality_score(df)

        # Generate output path if not specified
        if output_path is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = f"data_cleaning_report_{session_id}_{timestamp}.{format}"

        # Generate report based on format
        if format == "json":
            report_data = _generate_json_report(session_id, df, history, quality)
            with open(output_path, "w") as f:
                json.dump(report_data, f, indent=2, default=str)
            result = {
                "success": True,
                "format": format,
                "output_path": output_path,
                "quality_score": quality["overall"],
                "report_data": report_data,
            }

        elif format == "html":
            html_content = _generate_html_report(
                session_id, df, history, quality, include_samples, max_samples
            )
            with open(output_path, "w") as f:
                f.write(html_content)
            result = {
                "success": True,
                "format": format,
                "output_path": output_path,
                "quality_score": quality["overall"],
            }

        elif format == "pdf":
            _generate_pdf_report(session_id, df, history, quality, output_path)
            result = {
                "success": True,
                "format": format,
                "output_path": output_path,
                "quality_score": quality["overall"],
            }

        # Record operation
        session.record_operation(
            OperationType.EXPORT,
            {
                "tool": "generate_report",
                "format": format,
                "output_path": output_path,
                "quality_score": quality["overall"],
            },
        )

        if ctx:
            await ctx.info(
                f"Report generated: {output_path} (Quality Score: {quality['overall']}%)"
            )

        return result

    except Exception as e:
        logger.error(f"Error generating report: {e!s}")
        return {"success": False, "error": str(e)}
