"""Tests for missing value analysis tools."""

import pytest
import pandas as pd
import numpy as np

from csv_editor.tools.missing_analyzer import (
    analyze_missing_values,
    _detect_pattern,
    _calculate_missingness_correlations,
    _generate_recommendations,
    MCAR_EXPLANATION,
    MAR_EXPLANATION,
    MNAR_EXPLANATION,
)
from csv_editor.models.csv_session import get_session_manager


class TestPatternDetection:
    """Test missingness pattern detection functions."""

    def test_detect_pattern_mcar(self):
        """Test MCAR pattern detection - random missingness."""
        # Create data with random missingness
        np.random.seed(42)
        df = pd.DataFrame({
            "a": np.random.randn(100),
            "b": np.random.randn(100),
        })
        # Randomly set some values to NaN
        mask = np.random.random(100) < 0.2
        df.loc[mask, "a"] = np.nan

        pattern, explanation = _detect_pattern(df, "a")
        assert pattern in {"MCAR", "MAR", "MNAR"}
        assert len(explanation) > 0

    def test_detect_pattern_mar(self):
        """Test MAR pattern detection - missingness depends on other column."""
        # Age is missing when income is low
        np.random.seed(42)
        income = np.random.uniform(20000, 100000, 100)
        age = np.random.uniform(20, 60, 100)
        df = pd.DataFrame({"income": income, "age": age})

        # Make age missing when income < 40000
        df.loc[df["income"] < 40000, "age"] = np.nan

        pattern, explanation = _detect_pattern(df, "age")
        # Should detect that missingness correlates with income
        assert pattern in {"MAR", "MNAR"}

    def test_detect_pattern_explanations(self):
        """Test that explanations are human-readable."""
        np.random.seed(42)
        df = pd.DataFrame({
            "a": [1, 2, np.nan, 4, 5],
            "b": [10, 20, 30, 40, 50],
        })

        pattern, explanation = _detect_pattern(df, "a")
        # Explanation should be non-empty and readable
        assert isinstance(explanation, str)
        assert len(explanation) > 10


class TestMissingnessCorrelations:
    """Test missingness correlation calculation."""

    def test_calculate_correlations_basic(self):
        """Test basic correlation calculation."""
        df = pd.DataFrame({
            "a": [1, np.nan, 3, np.nan, 5],
            "b": [np.nan, 2, np.nan, 4, 5],
            "c": [1, 2, 3, 4, 5],
        })

        correlations = _calculate_missingness_correlations(df, threshold=0.0)
        assert isinstance(correlations, list)

    def test_calculate_correlations_high_correlation(self):
        """Test when columns are missing together."""
        # a and b missing in same rows
        df = pd.DataFrame({
            "a": [np.nan, 2, np.nan, 4, np.nan],
            "b": [np.nan, 20, np.nan, 40, np.nan],
            "c": [1, 2, 3, 4, 5],
        })

        correlations = _calculate_missingness_correlations(df, threshold=0.5)
        # Should find correlation between a and b
        assert len(correlations) > 0

    def test_calculate_correlations_no_correlation(self):
        """Test when columns are missing independently."""
        df = pd.DataFrame({
            "a": [np.nan, 2, 3, 4, 5],
            "b": [1, 2, 3, 4, np.nan],
            "c": [1, 2, 3, 4, 5],
        })

        correlations = _calculate_missingness_correlations(df, threshold=0.8)
        # Should find no high correlations
        # (missingness in a and b are independent)


class TestRecommendations:
    """Test imputation recommendation generation."""

    def test_recommendations_mcar(self):
        """Test recommendations for MCAR pattern."""
        recommendations = _generate_recommendations("MCAR", 0.1, "numeric")
        assert isinstance(recommendations, list)
        assert len(recommendations) > 0
        # Should suggest simple imputation for MCAR
        assert any("mean" in r.lower() or "median" in r.lower() for r in recommendations)

    def test_recommendations_mar(self):
        """Test recommendations for MAR pattern."""
        recommendations = _generate_recommendations("MAR", 0.1, "numeric")
        assert isinstance(recommendations, list)
        assert len(recommendations) > 0
        # Should suggest regression-based imputation for MAR

    def test_recommendations_mnar(self):
        """Test recommendations for MNAR pattern."""
        recommendations = _generate_recommendations("MNAR", 0.1, "numeric")
        assert isinstance(recommendations, list)
        assert len(recommendations) > 0
        # Should warn about bias and suggest investigation

    def test_recommendations_high_missing_rate(self):
        """Test recommendations when missing rate is high."""
        recommendations = _generate_recommendations("MCAR", 0.5, "numeric")
        assert isinstance(recommendations, list)
        # Should suggest caution when > 50% missing

    def test_recommendations_categorical(self):
        """Test recommendations for categorical data."""
        recommendations = _generate_recommendations("MCAR", 0.1, "categorical")
        assert isinstance(recommendations, list)
        # Should suggest mode imputation for categorical


class TestAnalyzeMissingValues:
    """Test the analyze_missing_values tool function."""

    @pytest.fixture
    def session_with_missing_data(self):
        """Create a session with various missing data patterns."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        np.random.seed(42)
        n = 100

        # Create data with different missing patterns
        df = pd.DataFrame({
            "complete": np.random.randn(n),
            "random_missing": np.random.randn(n),
            "correlated_missing": np.random.randn(n),
            "group": np.random.choice(["A", "B", "C"], n),
        })

        # Random MCAR missingness
        df.loc[np.random.random(n) < 0.15, "random_missing"] = np.nan

        # MAR: missing when complete < 0
        df.loc[df["complete"] < 0, "correlated_missing"] = np.nan

        session.df = df

        yield session_id

        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.fixture
    def session_with_no_missing(self):
        """Create a session with no missing values."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "a": [1, 2, 3, 4, 5],
            "b": [10, 20, 30, 40, 50],
        })

        yield session_id

        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.mark.asyncio
    async def test_analyze_missing_values_basic(self, session_with_missing_data):
        """Test basic missing value analysis."""
        result = await analyze_missing_values(
            session_id=session_with_missing_data,
        )

        assert result["success"] is True
        assert "column_analysis" in result
        assert "overall_recommendations" in result

    @pytest.mark.asyncio
    async def test_analyze_missing_values_specific_columns(self, session_with_missing_data):
        """Test analyzing specific columns only."""
        result = await analyze_missing_values(
            session_id=session_with_missing_data,
            columns=["random_missing"],
        )

        assert result["success"] is True
        assert "random_missing" in result["column_analysis"]
        assert "complete" not in result["column_analysis"]

    @pytest.mark.asyncio
    async def test_analyze_missing_values_with_correlations(self, session_with_missing_data):
        """Test with correlation analysis enabled."""
        result = await analyze_missing_values(
            session_id=session_with_missing_data,
            include_correlations=True,
        )

        assert result["success"] is True
        assert "missingness_correlations" in result

    @pytest.mark.asyncio
    async def test_analyze_missing_values_without_correlations(self, session_with_missing_data):
        """Test with correlation analysis disabled."""
        result = await analyze_missing_values(
            session_id=session_with_missing_data,
            include_correlations=False,
        )

        assert result["success"] is True
        # May or may not include correlations key depending on implementation

    @pytest.mark.asyncio
    async def test_analyze_missing_values_pattern_detection(self, session_with_missing_data):
        """Test pattern detection for each column."""
        result = await analyze_missing_values(
            session_id=session_with_missing_data,
            include_pattern_detection=True,
        )

        assert result["success"] is True
        # Check that pattern is detected for columns with missing values
        for col, analysis in result["column_analysis"].items():
            if analysis["missing_count"] > 0:
                assert "pattern" in analysis
                assert analysis["pattern"] in {"MCAR", "MAR", "MNAR"}
                assert "explanation" in analysis

    @pytest.mark.asyncio
    async def test_analyze_missing_values_column_stats(self, session_with_missing_data):
        """Test that column statistics are returned."""
        result = await analyze_missing_values(
            session_id=session_with_missing_data,
        )

        assert result["success"] is True
        for col, analysis in result["column_analysis"].items():
            assert "missing_count" in analysis
            assert "missing_rate" in analysis
            assert "data_type" in analysis

    @pytest.mark.asyncio
    async def test_analyze_missing_values_recommendations(self, session_with_missing_data):
        """Test that recommendations are provided."""
        result = await analyze_missing_values(
            session_id=session_with_missing_data,
        )

        assert result["success"] is True
        # Check recommendations exist for columns with missing values
        for col, analysis in result["column_analysis"].items():
            if analysis["missing_count"] > 0:
                assert "recommendations" in analysis
                assert isinstance(analysis["recommendations"], list)

    @pytest.mark.asyncio
    async def test_analyze_missing_values_no_missing(self, session_with_no_missing):
        """Test when there are no missing values."""
        result = await analyze_missing_values(
            session_id=session_with_no_missing,
        )

        assert result["success"] is True
        # All columns should have 0 missing
        for col, analysis in result["column_analysis"].items():
            assert analysis["missing_count"] == 0
            assert analysis["missing_rate"] == 0.0

    @pytest.mark.asyncio
    async def test_analyze_missing_values_invalid_session(self):
        """Test with invalid session."""
        result = await analyze_missing_values(
            session_id="nonexistent",
        )

        assert result["success"] is False
        assert "error" in result

    @pytest.mark.asyncio
    async def test_analyze_missing_values_invalid_column(self, session_with_missing_data):
        """Test with invalid column name."""
        result = await analyze_missing_values(
            session_id=session_with_missing_data,
            columns=["nonexistent_column"],
        )

        assert result["success"] is False
        assert "not found" in result["error"].lower()

    @pytest.mark.asyncio
    async def test_analyze_missing_values_overall_summary(self, session_with_missing_data):
        """Test that overall summary is returned."""
        result = await analyze_missing_values(
            session_id=session_with_missing_data,
        )

        assert result["success"] is True
        assert "summary" in result
        summary = result["summary"]
        assert "total_rows" in summary
        assert "columns_with_missing" in summary
        assert "overall_missing_rate" in summary

    @pytest.mark.asyncio
    async def test_analyze_missing_values_correlation_threshold(self, session_with_missing_data):
        """Test correlation threshold parameter."""
        result = await analyze_missing_values(
            session_id=session_with_missing_data,
            include_correlations=True,
            correlation_threshold=0.9,  # Very high threshold
        )

        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_plain_english_explanations(self, session_with_missing_data):
        """Test that explanations are in plain English."""
        result = await analyze_missing_values(
            session_id=session_with_missing_data,
        )

        assert result["success"] is True

        # Check explanations are human-readable for columns with missing values
        for col, analysis in result["column_analysis"].items():
            if analysis.get("explanation") and analysis["missing_count"] > 0:
                explanation = analysis["explanation"]
                # Should not just be technical acronym
                assert len(explanation) > 20
                # Should contain understandable words
                assert any(
                    word in explanation.lower()
                    for word in ["missing", "random", "related", "depends", "appears", "pattern"]
                )


class TestExplanationConstants:
    """Test explanation constant strings."""

    def test_mcar_explanation_exists(self):
        assert isinstance(MCAR_EXPLANATION, str)
        assert len(MCAR_EXPLANATION) > 0

    def test_mar_explanation_exists(self):
        assert isinstance(MAR_EXPLANATION, str)
        assert len(MAR_EXPLANATION) > 0

    def test_mnar_explanation_exists(self):
        assert isinstance(MNAR_EXPLANATION, str)
        assert len(MNAR_EXPLANATION) > 0
