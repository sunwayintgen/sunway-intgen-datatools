"""Missing value analysis tools for detecting missingness patterns."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from fastmcp import Context

from ..models.csv_session import get_session_manager
from ..models.data_models import OperationType

logger = logging.getLogger(__name__)

# Plain English explanations for missingness patterns
MCAR_EXPLANATION = (
    "Missing values appear random - no pattern detected. "
    "The missingness does not depend on any observed or unobserved data."
)

MAR_EXPLANATION = (
    "Missingness appears related to other columns in the data. "
    "The probability of missing values depends on other observed variables."
)

MNAR_EXPLANATION = (
    "Missingness may be related to the missing value itself. "
    "The probability of missing depends on the unobserved value, which can introduce bias."
)


def _get_data_type(series: pd.Series) -> str:
    """
    Determine if a series is numeric or categorical.

    Args:
        series: Pandas series to analyze

    Returns:
        'numeric' or 'categorical'
    """
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    return "categorical"


def _detect_pattern(
    df: pd.DataFrame, column: str, other_columns: Optional[List[str]] = None
) -> Tuple[str, str]:
    """
    Detect the missingness pattern for a column (MCAR, MAR, or MNAR).

    Uses statistical tests to classify the pattern:
    - MCAR: Missing Completely At Random - no pattern, safe to ignore
    - MAR: Missing At Random - missingness depends on other observed columns
    - MNAR: Missing Not At Random - missingness depends on unobserved value

    Args:
        df: DataFrame to analyze
        column: Column to analyze for missingness
        other_columns: Other columns to check for MAR correlation

    Returns:
        Tuple of (pattern, explanation)
    """
    if column not in df.columns:
        return "UNKNOWN", "Column not found in data"

    missing_mask = df[column].isna()
    missing_count = missing_mask.sum()
    total_count = len(df)

    if missing_count == 0:
        return "COMPLETE", "No missing values in this column"

    if missing_count == total_count:
        return "MNAR", "All values are missing - cannot determine pattern, likely MNAR"

    # Get other numeric columns for comparison
    if other_columns is None:
        other_columns = [
            col for col in df.columns if col != column and pd.api.types.is_numeric_dtype(df[col])
        ]

    # Test for MAR: Check if missingness correlates with other columns
    mar_evidence = False
    mar_correlated_cols = []

    for other_col in other_columns:
        if other_col == column:
            continue

        other_series = df[other_col]
        if not pd.api.types.is_numeric_dtype(other_series):
            continue

        # Skip if other column has all missing values
        if other_series.isna().all():
            continue

        # Create missingness indicator (1 = missing, 0 = not missing)
        missing_indicator = missing_mask.astype(int)

        # Calculate point-biserial correlation (correlation between binary and continuous)
        # Drop rows where other_col is missing for fair comparison
        valid_mask = ~other_series.isna()
        if valid_mask.sum() < 10:
            continue

        indicator_values = missing_indicator[valid_mask].values
        other_values = other_series[valid_mask].values

        # Calculate correlation
        try:
            # Use numpy corrcoef for correlation
            if np.std(indicator_values) > 0 and np.std(other_values) > 0:
                correlation = np.corrcoef(indicator_values, other_values)[0, 1]

                # If correlation is significant (|r| > 0.2), likely MAR
                if not np.isnan(correlation) and abs(correlation) > 0.2:
                    mar_evidence = True
                    mar_correlated_cols.append(other_col)
        except (ValueError, FloatingPointError):
            continue

    # Try scipy t-test for more rigorous MCAR testing if available
    mcar_evidence = False
    try:
        from scipy import stats

        # Compare means of other columns between missing/non-missing groups
        for other_col in other_columns:
            if other_col == column:
                continue

            other_series = df[other_col]
            if not pd.api.types.is_numeric_dtype(other_series):
                continue

            group_missing = other_series[missing_mask].dropna()
            group_complete = other_series[~missing_mask].dropna()

            if len(group_missing) > 5 and len(group_complete) > 5:
                try:
                    _, p_value = stats.ttest_ind(group_missing, group_complete, equal_var=False)
                    if p_value > 0.05:  # Not significantly different = evidence for MCAR
                        mcar_evidence = True
                except (ValueError, RuntimeWarning):
                    continue
    except ImportError:
        # scipy not available, use simple heuristic
        pass

    # Classify pattern
    if mar_evidence:
        correlated_str = ", ".join(mar_correlated_cols[:3])
        if len(mar_correlated_cols) > 3:
            correlated_str += f", and {len(mar_correlated_cols) - 3} more"
        explanation = (
            f"{MAR_EXPLANATION} "
            f"Missingness is correlated with: {correlated_str}."
        )
        return "MAR", explanation
    elif mcar_evidence:
        explanation = MCAR_EXPLANATION
        return "MCAR", explanation
    else:
        # Default to MCAR with less confidence if no clear pattern
        # In practice, true MNAR is hard to detect without domain knowledge
        missing_rate = missing_count / total_count
        if missing_rate > 0.3:
            explanation = (
                f"High missing rate ({missing_rate:.1%}) with no clear pattern. "
                "Could be MCAR or MNAR - investigate the data collection process."
            )
            return "MNAR", explanation
        else:
            explanation = (
                f"{MCAR_EXPLANATION} "
                "However, MNAR cannot be ruled out without domain knowledge."
            )
            return "MCAR", explanation


def _calculate_missingness_correlations(
    df: pd.DataFrame, threshold: float = 0.3, columns: Optional[List[str]] = None
) -> List[Dict[str, Any]]:
    """
    Calculate correlations between missingness indicators of different columns.

    Identifies which columns tend to be missing together.

    Args:
        df: DataFrame to analyze
        threshold: Minimum correlation to report
        columns: Columns to analyze (default: all)

    Returns:
        List of correlation pairs above threshold
    """
    if columns is None:
        columns = df.columns.tolist()

    # Filter to columns with at least some missing values
    cols_with_missing = [col for col in columns if df[col].isna().any()]

    if len(cols_with_missing) < 2:
        return []

    # Create missingness indicator matrix
    missing_matrix = df[cols_with_missing].isna().astype(int)

    correlations = []
    for i, col1 in enumerate(cols_with_missing):
        for col2 in cols_with_missing[i + 1 :]:
            # Calculate correlation between missingness indicators
            try:
                indicator1 = missing_matrix[col1].values
                indicator2 = missing_matrix[col2].values

                if np.std(indicator1) > 0 and np.std(indicator2) > 0:
                    corr = np.corrcoef(indicator1, indicator2)[0, 1]

                    if not np.isnan(corr) and abs(corr) >= threshold:
                        correlations.append({
                            "column1": col1,
                            "column2": col2,
                            "correlation": round(corr, 3),
                            "interpretation": (
                                "Often missing together"
                                if corr > 0
                                else "Inversely missing (one present when other missing)"
                            ),
                        })
            except (ValueError, FloatingPointError):
                continue

    # Sort by absolute correlation descending
    correlations.sort(key=lambda x: abs(x["correlation"]), reverse=True)
    return correlations


def _generate_recommendations(
    pattern: str, missing_rate: float, data_type: str
) -> List[str]:
    """
    Generate imputation recommendations based on missingness pattern.

    Args:
        pattern: MCAR, MAR, or MNAR
        missing_rate: Proportion of missing values (0-1)
        data_type: 'numeric' or 'categorical'

    Returns:
        List of recommendation strings
    """
    recommendations = []

    if pattern == "COMPLETE":
        return ["No missing values - no imputation needed"]

    # High missing rate warning
    if missing_rate > 0.5:
        recommendations.append(
            f"Warning: High missing rate ({missing_rate:.1%}). "
            "Consider if this column should be dropped or if more data is needed."
        )
    elif missing_rate > 0.3:
        recommendations.append(
            f"Caution: Moderate missing rate ({missing_rate:.1%}). "
            "Imputation results should be validated carefully."
        )

    if pattern == "MCAR":
        if data_type == "numeric":
            recommendations.extend([
                "Safe to use mean or median imputation",
                "Consider using mode for discrete numeric values",
                "Multiple imputation will preserve variance",
            ])
        else:
            recommendations.extend([
                "Safe to use mode (most frequent value) imputation",
                "Consider 'Unknown' category if missingness is meaningful",
            ])

    elif pattern == "MAR":
        if data_type == "numeric":
            recommendations.extend([
                "Consider regression-based imputation using correlated columns",
                "K-nearest neighbors (KNN) imputation recommended",
                "Multiple Imputation by Chained Equations (MICE) is ideal",
                "Simple mean/median may introduce bias",
            ])
        else:
            recommendations.extend([
                "Consider using correlated columns to predict missing category",
                "KNN imputation can work for categorical data",
                "Simple mode imputation may introduce bias",
            ])

    elif pattern == "MNAR":
        recommendations.extend([
            "Investigate why these values are missing - likely systematic cause",
            "Simple imputation will introduce bias",
            "Consider creating a 'missing' indicator column",
            "Domain expertise needed to determine appropriate handling",
            "Selection models or pattern-mixture models may be needed for analysis",
        ])

    # Low missing rate shortcut
    if missing_rate < 0.05:
        recommendations.append(
            "Low missing rate - simple deletion (listwise or pairwise) is also acceptable"
        )

    return recommendations


async def analyze_missing_values(
    session_id: str,
    columns: Optional[List[str]] = None,
    include_correlations: bool = True,
    include_pattern_detection: bool = True,
    correlation_threshold: float = 0.3,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """
    Analyze missing values to detect patterns and recommend imputation strategies.

    Args:
        session_id: Session identifier
        columns: Specific columns to analyze (default: all columns)
        include_correlations: Whether to calculate missingness correlations
        include_pattern_detection: Whether to detect MCAR/MAR/MNAR patterns
        correlation_threshold: Minimum correlation to report (0-1)
        ctx: FastMCP context

    Returns:
        Dict with:
            - success: bool
            - column_analysis: Per-column stats, patterns, and recommendations
            - missingness_correlations: Which columns are missing together
            - summary: Overall statistics
            - overall_recommendations: General strategies
    """
    try:
        manager = get_session_manager()
        session = manager.get_session(session_id)

        if not session or session.df is None:
            return {"success": False, "error": "Invalid session or no data loaded"}

        df = session.df

        # Determine columns to analyze
        if columns is None:
            columns = df.columns.tolist()
        else:
            missing_cols = [col for col in columns if col not in df.columns]
            if missing_cols:
                return {"success": False, "error": f"Columns not found: {missing_cols}"}

        if ctx:
            await ctx.info(f"Analyzing missing values in {len(columns)} columns...")

        # Analyze each column
        column_analysis: Dict[str, Dict[str, Any]] = {}
        total_missing = 0
        columns_with_missing = 0

        for col in columns:
            series = df[col]
            missing_count = series.isna().sum()
            total_count = len(series)
            missing_rate = missing_count / total_count if total_count > 0 else 0.0
            data_type = _get_data_type(series)

            analysis: Dict[str, Any] = {
                "missing_count": int(missing_count),
                "missing_rate": round(missing_rate, 4),
                "total_count": total_count,
                "data_type": data_type,
            }

            if missing_count > 0:
                total_missing += missing_count
                columns_with_missing += 1

                if include_pattern_detection:
                    pattern, explanation = _detect_pattern(df, col, columns)
                    analysis["pattern"] = pattern
                    analysis["explanation"] = explanation

                    recommendations = _generate_recommendations(
                        pattern, missing_rate, data_type
                    )
                    analysis["recommendations"] = recommendations
            else:
                analysis["pattern"] = "COMPLETE"
                analysis["explanation"] = "No missing values"
                analysis["recommendations"] = ["No imputation needed"]

            column_analysis[col] = analysis

        # Calculate missingness correlations
        missingness_correlations = []
        if include_correlations:
            missingness_correlations = _calculate_missingness_correlations(
                df, threshold=correlation_threshold, columns=columns
            )

        # Build summary
        total_cells = len(df) * len(columns)
        overall_missing_rate = total_missing / total_cells if total_cells > 0 else 0.0

        summary = {
            "total_rows": len(df),
            "total_columns": len(columns),
            "columns_with_missing": columns_with_missing,
            "total_missing_values": int(total_missing),
            "overall_missing_rate": round(overall_missing_rate, 4),
        }

        # Generate overall recommendations
        overall_recommendations = []
        if overall_missing_rate > 0.3:
            overall_recommendations.append(
                "High overall missing rate. Consider data quality assessment."
            )
        if missingness_correlations:
            overall_recommendations.append(
                f"Found {len(missingness_correlations)} column pair(s) with correlated missingness. "
                "This may indicate systematic data collection issues."
            )
        if columns_with_missing == 0:
            overall_recommendations.append("Data is complete - no imputation needed.")

        # Record operation
        session.record_operation(
            OperationType.VALIDATE,
            {
                "tool": "analyze_missing_values",
                "columns_analyzed": len(columns),
                "columns_with_missing": columns_with_missing,
                "overall_missing_rate": summary["overall_missing_rate"],
            },
        )

        if ctx:
            await ctx.info(
                f"Missing value analysis complete: {columns_with_missing} columns with missing values, "
                f"{summary['overall_missing_rate']:.1%} overall missing rate"
            )

        return {
            "success": True,
            "column_analysis": column_analysis,
            "missingness_correlations": missingness_correlations,
            "summary": summary,
            "overall_recommendations": overall_recommendations,
        }

    except Exception as e:
        logger.error(f"Error analyzing missing values: {e!s}")
        return {"success": False, "error": str(e)}
