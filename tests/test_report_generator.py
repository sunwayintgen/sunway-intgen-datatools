"""Tests for report generator tools."""

import json
import os
import pytest
import pandas as pd
import tempfile

from csv_editor.tools.report_generator import (
    _calculate_quality_score,
    _get_quality_class,
    _get_metric_badge,
    _generate_json_report,
    generate_report,
    HAS_REPORTLAB,
    HAS_JINJA2,
)
from csv_editor.models.csv_session import get_session_manager


class TestQualityMetrics:
    """Test quality metric calculation functions."""

    def test_calculate_quality_score_perfect(self):
        df = pd.DataFrame({
            "col1": [1, 2, 3],
            "col2": ["a", "b", "c"],
        })
        result = _calculate_quality_score(df)

        assert result["completeness"] == 100.0
        assert result["overall"] > 90

    def test_calculate_quality_score_with_nulls(self):
        df = pd.DataFrame({
            "col1": [1, None, 3],
            "col2": ["a", "b", None],
        })
        result = _calculate_quality_score(df)

        assert result["completeness"] < 100
        assert result["null_count"] == 2

    def test_calculate_quality_score_empty_df(self):
        df = pd.DataFrame()
        result = _calculate_quality_score(df)

        assert "overall" in result

    def test_get_quality_class_excellent(self):
        assert _get_quality_class(95) == "quality-excellent"

    def test_get_quality_class_good(self):
        assert _get_quality_class(80) == "quality-good"

    def test_get_quality_class_fair(self):
        assert _get_quality_class(65) == "quality-fair"

    def test_get_quality_class_poor(self):
        assert _get_quality_class(45) == "quality-poor"

    def test_get_quality_class_critical(self):
        assert _get_quality_class(30) == "quality-critical"

    def test_get_metric_badge_success(self):
        badge_class, status = _get_metric_badge(95)
        assert badge_class == "badge-success"
        assert status == "Excellent"

    def test_get_metric_badge_warning(self):
        badge_class, status = _get_metric_badge(65)
        assert badge_class == "badge-warning"
        assert status == "Fair"

    def test_get_metric_badge_error(self):
        badge_class, status = _get_metric_badge(50)
        assert badge_class == "badge-error"
        assert status == "Needs Attention"


class TestJsonReport:
    """Test JSON report generation."""

    def test_generate_json_report_structure(self):
        df = pd.DataFrame({
            "col1": [1, 2, 3],
            "col2": ["a", "b", "c"],
        })
        quality = _calculate_quality_score(df)
        history = []

        result = _generate_json_report("test_session", df, history, quality)

        assert result["report_type"] == "data_cleaning_report"
        assert result["version"] == "1.0"
        assert "generated_at" in result
        assert result["session_id"] == "test_session"
        assert "summary" in result
        assert "quality_metrics" in result
        assert "data_profile" in result

    def test_generate_json_report_summary(self):
        df = pd.DataFrame({
            "col1": [1, 2, 3],
            "col2": ["a", "b", "c"],
        })
        quality = _calculate_quality_score(df)

        result = _generate_json_report("test", df, [], quality)

        assert result["summary"]["total_rows"] == 3
        assert result["summary"]["total_columns"] == 2
        assert "col1" in result["summary"]["columns"]
        assert "col2" in result["summary"]["columns"]


class TestGenerateReportTool:
    """Test the generate_report tool function."""

    @pytest.fixture
    def session_with_data(self):
        """Create a session with test data."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "name": ["John", "Jane", "Bob"],
            "age": [30, 25, None],
            "city": ["New York", "Los Angeles", "Chicago"],
        })

        yield session_id

        # Cleanup
        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.mark.asyncio
    async def test_generate_json_report(self, session_with_data):
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            output_path = f.name

        try:
            result = await generate_report(
                session_id=session_with_data,
                format="json",
                output_path=output_path,
            )

            assert result["success"] is True
            assert result["format"] == "json"
            assert "quality_score" in result

            # Verify file was created
            assert os.path.exists(output_path)

            # Verify JSON content
            with open(output_path) as f:
                data = json.load(f)
            assert data["summary"]["total_rows"] == 3

        finally:
            if os.path.exists(output_path):
                os.unlink(output_path)

    @pytest.mark.asyncio
    async def test_generate_html_report(self, session_with_data):
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
            output_path = f.name

        try:
            result = await generate_report(
                session_id=session_with_data,
                format="html",
                output_path=output_path,
            )

            assert result["success"] is True
            assert result["format"] == "html"

            # Verify file was created
            assert os.path.exists(output_path)

            # Verify HTML content
            with open(output_path) as f:
                content = f.read()
            assert "<html" in content
            assert "Data Cleaning Report" in content

        finally:
            if os.path.exists(output_path):
                os.unlink(output_path)

    @pytest.mark.asyncio
    @pytest.mark.skipif(not HAS_REPORTLAB, reason="reportlab not installed")
    async def test_generate_pdf_report(self, session_with_data):
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            output_path = f.name

        try:
            result = await generate_report(
                session_id=session_with_data,
                format="pdf",
                output_path=output_path,
            )

            assert result["success"] is True
            assert result["format"] == "pdf"

            # Verify file was created
            assert os.path.exists(output_path)
            assert os.path.getsize(output_path) > 0

        finally:
            if os.path.exists(output_path):
                os.unlink(output_path)

    @pytest.mark.asyncio
    async def test_generate_report_auto_path(self, session_with_data):
        result = await generate_report(
            session_id=session_with_data,
            format="json",
        )

        assert result["success"] is True
        assert "output_path" in result

        # Clean up auto-generated file
        if os.path.exists(result["output_path"]):
            os.unlink(result["output_path"])

    @pytest.mark.asyncio
    async def test_generate_report_invalid_format(self, session_with_data):
        result = await generate_report(
            session_id=session_with_data,
            format="invalid",
        )

        assert result["success"] is False
        assert "Invalid format" in result["error"]

    @pytest.mark.asyncio
    async def test_generate_report_invalid_session(self):
        result = await generate_report(
            session_id="nonexistent",
            format="json",
        )

        assert result["success"] is False

    @pytest.mark.asyncio
    async def test_generate_report_quality_score(self, session_with_data):
        result = await generate_report(
            session_id=session_with_data,
            format="json",
        )

        assert result["success"] is True
        assert "quality_score" in result
        assert 0 <= result["quality_score"] <= 100

        # Clean up
        if "output_path" in result and os.path.exists(result["output_path"]):
            os.unlink(result["output_path"])

    @pytest.mark.asyncio
    @pytest.mark.skipif(not HAS_REPORTLAB, reason="reportlab not installed")
    async def test_generate_pdf_without_reportlab(self, session_with_data, monkeypatch):
        # Simulate reportlab not being available
        import csv_editor.tools.report_generator as rg
        monkeypatch.setattr(rg, "HAS_REPORTLAB", False)

        result = await generate_report(
            session_id=session_with_data,
            format="pdf",
        )

        assert result["success"] is False
        assert "reportlab" in result["error"].lower()
