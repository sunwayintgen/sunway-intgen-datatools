"""Fuzzy duplicate detection tools for finding near-duplicate records."""

from __future__ import annotations

import logging
import re
import string
from collections import defaultdict
from typing import Any, Dict, List, Optional

import pandas as pd
from fastmcp import Context
from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler, Levenshtein

from ..models.csv_session import get_session_manager
from ..models.data_models import OperationType

logger = logging.getLogger(__name__)

# Supported similarity algorithms
SUPPORTED_ALGORITHMS = {"jaro_winkler", "levenshtein", "ratio"}


class UnionFind:
    """Union-Find data structure for clustering duplicate groups."""

    def __init__(self, n: int) -> None:
        """Initialize Union-Find with n elements."""
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        """Find the root of element x with path compression."""
        if self.parent[x] != x:
            self.parent[x] = self.find(self.parent[x])
        return self.parent[x]

    def union(self, x: int, y: int) -> None:
        """Union the sets containing x and y using rank heuristic."""
        px, py = self.find(x), self.find(y)
        if px == py:
            return
        if self.rank[px] < self.rank[py]:
            px, py = py, px
        self.parent[py] = px
        if self.rank[px] == self.rank[py]:
            self.rank[px] += 1


def _normalize_text(value: Any) -> str:
    """
    Normalize text for comparison.

    - Convert to lowercase
    - Strip whitespace
    - Remove punctuation

    Args:
        value: Value to normalize

    Returns:
        Normalized string
    """
    if value is None or pd.isna(value):
        return ""

    text = str(value).lower().strip()
    # Remove punctuation
    text = text.translate(str.maketrans("", "", string.punctuation))
    # Normalize whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _calculate_similarity(str1: str, str2: str, algorithm: str = "jaro_winkler") -> float:
    """
    Calculate similarity between two strings.

    Args:
        str1: First string
        str2: Second string
        algorithm: Algorithm to use ('jaro_winkler', 'levenshtein', 'ratio')

    Returns:
        Similarity score between 0 and 1
    """
    if not str1 and not str2:
        return 1.0
    if not str1 or not str2:
        return 0.0

    if algorithm == "jaro_winkler":
        # JaroWinkler.similarity returns 0-1 directly
        return JaroWinkler.similarity(str1, str2)
    elif algorithm == "levenshtein":
        # Levenshtein normalized_similarity returns 0-1
        return Levenshtein.normalized_similarity(str1, str2)
    elif algorithm == "ratio":
        # fuzz.ratio returns 0-100, normalize to 0-1
        return fuzz.ratio(str1, str2) / 100.0
    else:
        raise ValueError(f"Unsupported algorithm: {algorithm}")


def _calculate_weighted_similarity(
    row1: pd.Series,
    row2: pd.Series,
    columns: List[str],
    weights: Optional[Dict[str, float]],
    algorithm: str,
) -> float:
    """
    Calculate weighted similarity across multiple columns.

    Args:
        row1: First row
        row2: Second row
        columns: Columns to compare
        weights: Optional column weights (defaults to equal weight)
        algorithm: Similarity algorithm to use

    Returns:
        Weighted average similarity score
    """
    if weights is None:
        weights = {col: 1.0 / len(columns) for col in columns}
    else:
        # Normalize weights
        total = sum(weights.get(col, 0) for col in columns)
        if total == 0:
            total = 1.0
        weights = {col: weights.get(col, 0) / total for col in columns}

    total_similarity = 0.0
    for col in columns:
        val1 = _normalize_text(row1.get(col))
        val2 = _normalize_text(row2.get(col))
        similarity = _calculate_similarity(val1, val2, algorithm)
        total_similarity += similarity * weights.get(col, 0)

    return total_similarity


def _count_nulls(row: pd.Series) -> int:
    """Count null values in a row."""
    return row.isna().sum()


def _select_best_row(
    group_indices: List[int], df: pd.DataFrame, keep: str
) -> int:
    """
    Select the best row to keep from a duplicate group.

    Args:
        group_indices: Indices of rows in the group
        df: DataFrame
        keep: Strategy ('first', 'last', 'most_complete')

    Returns:
        Index of the row to keep
    """
    if keep == "first":
        return group_indices[0]
    elif keep == "last":
        return group_indices[-1]
    elif keep == "most_complete":
        # Keep row with fewest nulls
        null_counts = [(idx, _count_nulls(df.iloc[idx])) for idx in group_indices]
        null_counts.sort(key=lambda x: x[1])
        return null_counts[0][0]
    else:
        return group_indices[0]


async def detect_fuzzy_duplicates(
    session_id: str,
    columns: List[str],
    threshold: float = 0.85,
    algorithm: str = "jaro_winkler",
    weights: Optional[Dict[str, float]] = None,
    action: str = "flag",
    keep: str = "first",
    block_column: Optional[str] = None,
    max_comparisons: int = 100000,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """
    Detect near-duplicate records using string similarity algorithms.

    Args:
        session_id: Session identifier
        columns: List of column names to compare for similarity
        threshold: Minimum similarity score (0-1) to consider as duplicate.
            Default 0.85 means 85% similar.
        algorithm: Similarity algorithm:
            - 'jaro_winkler': Best for names (prefix-weighted)
            - 'levenshtein': Edit distance ratio
            - 'ratio': Simple ratio comparison
        weights: Optional dict of column weights (e.g., {"name": 0.7, "email": 0.3}).
            Columns not in dict get weight 0. If None, equal weights.
        action: Action to take:
            - 'flag': Return duplicate groups without modifying data
            - 'merge': Merge duplicate groups, keeping one row per group
        keep: Which row to keep when merging:
            - 'first': Keep first occurrence
            - 'last': Keep last occurrence
            - 'most_complete': Keep row with fewest null values
        block_column: Optional column to use for blocking (only compare rows
            with matching values in this column). Improves performance.
        max_comparisons: Maximum number of pairwise comparisons (safety limit).
            Default 100,000. Set to 0 for unlimited.
        ctx: FastMCP context

    Returns:
        Dict with:
            - success: bool
            - duplicate_groups: List of groups, each containing matching rows
            - statistics: duplicate count, rate, groups found, comparisons made
            - rows_before/rows_after: if merge applied
            - warning: if max_comparisons reached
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

        # Validate block_column if specified
        if block_column and block_column not in df.columns:
            return {"success": False, "error": f"Block column not found: {block_column}"}

        # Validate algorithm
        if algorithm not in SUPPORTED_ALGORITHMS:
            return {
                "success": False,
                "error": f"Invalid algorithm: {algorithm}. Supported: {SUPPORTED_ALGORITHMS}",
            }

        # Validate threshold
        if not 0 <= threshold <= 1:
            return {"success": False, "error": "Threshold must be between 0 and 1"}

        # Validate action
        if action not in {"flag", "merge"}:
            return {"success": False, "error": "Action must be 'flag' or 'merge'"}

        # Validate keep
        if keep not in {"first", "last", "most_complete"}:
            return {
                "success": False,
                "error": "Keep must be 'first', 'last', or 'most_complete'",
            }

        n = len(df)
        rows_before = n

        # Union-Find for clustering
        uf = UnionFind(n)
        comparisons_made = 0
        max_reached = False

        if ctx:
            await ctx.info(f"Starting fuzzy duplicate detection on {n} rows...")

        # Build blocks if blocking column specified
        if block_column:
            blocks: Dict[Any, List[int]] = defaultdict(list)
            for idx in range(n):
                block_value = df.iloc[idx][block_column]
                blocks[block_value].append(idx)
        else:
            # Single block with all indices
            blocks = {"__all__": list(range(n))}

        # Compare within blocks
        for block_key, indices in blocks.items():
            block_size = len(indices)
            for i in range(block_size):
                if max_comparisons > 0 and comparisons_made >= max_comparisons:
                    max_reached = True
                    break
                for j in range(i + 1, block_size):
                    if max_comparisons > 0 and comparisons_made >= max_comparisons:
                        max_reached = True
                        break

                    idx1, idx2 = indices[i], indices[j]
                    row1 = df.iloc[idx1]
                    row2 = df.iloc[idx2]

                    similarity = _calculate_weighted_similarity(
                        row1, row2, columns, weights, algorithm
                    )

                    if similarity >= threshold:
                        uf.union(idx1, idx2)

                    comparisons_made += 1

                if max_reached:
                    break
            if max_reached:
                break

        # Build groups from Union-Find
        groups_map: Dict[int, List[int]] = defaultdict(list)
        for idx in range(n):
            root = uf.find(idx)
            groups_map[root].append(idx)

        # Filter to only groups with 2+ members (actual duplicates)
        duplicate_groups_raw = [
            indices for indices in groups_map.values() if len(indices) > 1
        ]

        # Build output groups with row data
        duplicate_groups = []
        duplicate_count = 0
        for group_id, indices in enumerate(duplicate_groups_raw):
            group = {
                "group_id": group_id,
                "rows": [
                    {**df.iloc[idx].to_dict(), "__row_index": idx} for idx in indices
                ],
            }
            duplicate_groups.append(group)
            duplicate_count += len(indices)

        # Apply merge action if requested
        rows_after = n
        if action == "merge" and duplicate_groups_raw:
            indices_to_drop = []
            for indices in duplicate_groups_raw:
                best_idx = _select_best_row(indices, df, keep)
                for idx in indices:
                    if idx != best_idx:
                        indices_to_drop.append(idx)

            session.df = df.drop(df.index[indices_to_drop]).reset_index(drop=True)
            rows_after = len(session.df)

        # Calculate statistics
        duplicate_rate = (duplicate_count / n * 100) if n > 0 else 0.0

        statistics = {
            "total_rows": n,
            "duplicate_count": duplicate_count,
            "duplicate_rate": round(duplicate_rate, 2),
            "groups_found": len(duplicate_groups),
            "comparisons_made": comparisons_made,
        }

        # Record operation
        session.record_operation(
            OperationType.VALIDATE,
            {
                "tool": "detect_fuzzy_duplicates",
                "columns": columns,
                "threshold": threshold,
                "algorithm": algorithm,
                "action": action,
                "block_column": block_column,
                "duplicate_count": duplicate_count,
                "groups_found": len(duplicate_groups),
            },
        )

        if ctx:
            await ctx.info(
                f"Fuzzy duplicate detection complete: {len(duplicate_groups)} groups, "
                f"{duplicate_count} duplicates found"
            )

        result: Dict[str, Any] = {
            "success": True,
            "duplicate_groups": duplicate_groups,
            "statistics": statistics,
        }

        if action == "merge":
            result["rows_before"] = rows_before
            result["rows_after"] = rows_after

        if max_reached:
            result["warning"] = (
                f"Maximum comparisons limit ({max_comparisons}) reached. "
                "Results may be incomplete. Consider using block_column for better performance."
            )

        return result

    except Exception as e:
        logger.error(f"Error detecting fuzzy duplicates: {e!s}")
        return {"success": False, "error": str(e)}
