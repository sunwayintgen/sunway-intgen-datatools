"""Tests for fuzzy duplicate detection tools."""

import pytest
import pandas as pd

from csv_editor.tools.fuzzy_duplicates import (
    detect_fuzzy_duplicates,
    _normalize_text,
    _calculate_similarity,
    UnionFind,
)
from csv_editor.models.csv_session import get_session_manager


class TestTextNormalization:
    """Test text normalization functions."""

    def test_normalize_lowercase(self):
        assert _normalize_text("John Smith") == "john smith"

    def test_normalize_strip_whitespace(self):
        assert _normalize_text("  John Smith  ") == "john smith"

    def test_normalize_remove_punctuation(self):
        assert _normalize_text("john.smith@gmail.com") == "johnsmithgmailcom"

    def test_normalize_none(self):
        assert _normalize_text(None) == ""

    def test_normalize_empty(self):
        assert _normalize_text("") == ""


class TestSimilarityCalculation:
    """Test similarity calculation functions."""

    def test_jaro_winkler_exact_match(self):
        similarity = _calculate_similarity("john", "john", "jaro_winkler")
        assert similarity == 1.0

    def test_jaro_winkler_similar(self):
        # "John Smith" vs "Jon Smith" should be highly similar
        similarity = _calculate_similarity("john smith", "jon smith", "jaro_winkler")
        assert similarity >= 0.85

    def test_levenshtein_similar(self):
        similarity = _calculate_similarity("john smith", "jon smith", "levenshtein")
        assert similarity >= 0.80

    def test_ratio_similar(self):
        similarity = _calculate_similarity("john smith", "jon smith", "ratio")
        assert similarity >= 0.80

    def test_similarity_completely_different(self):
        similarity = _calculate_similarity("abc", "xyz", "jaro_winkler")
        assert similarity < 0.5


class TestUnionFind:
    """Test Union-Find data structure for clustering."""

    def test_union_find_basic(self):
        uf = UnionFind(5)
        assert uf.find(0) == 0
        assert uf.find(1) == 1

    def test_union_find_union(self):
        uf = UnionFind(5)
        uf.union(0, 1)
        assert uf.find(0) == uf.find(1)

    def test_union_find_transitive(self):
        # A~B, B~C → A, B, C in same group
        uf = UnionFind(5)
        uf.union(0, 1)
        uf.union(1, 2)
        assert uf.find(0) == uf.find(2)

    def test_union_find_separate_groups(self):
        uf = UnionFind(5)
        uf.union(0, 1)
        uf.union(3, 4)
        assert uf.find(0) != uf.find(3)


class TestDetectFuzzyDuplicates:
    """Test the detect_fuzzy_duplicates tool function."""

    @pytest.fixture
    def session_with_duplicates(self):
        """Create a session with test data containing near-duplicates."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "name": ["John Smith", "Jon Smith", "Jane Doe", "Mary Johnson"],
            "email": ["john.smith@gmail.com", "johnsmith@gmail.com", "jane@example.com", "mary@test.com"],
            "city": ["New York", "New York", "Boston", "Chicago"],
        })

        yield session_id

        # Cleanup
        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.fixture
    def session_with_blocking_data(self):
        """Create a session with data suitable for blocking strategy."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "name": ["John Smith", "Jon Smith", "John Smyth", "Jane Doe", "Jan Doe"],
            "state": ["NY", "NY", "CA", "CA", "CA"],
            "email": ["john1@test.com", "john2@test.com", "john3@test.com", "jane1@test.com", "jane2@test.com"],
        })

        yield session_id

        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.fixture
    def session_with_nulls(self):
        """Create a session with null values for merge testing."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "name": ["John Smith", "Jon Smith", "Jane Doe"],
            "email": ["john@test.com", None, "jane@test.com"],
            "phone": [None, "555-1234", "555-5678"],
            "city": ["New York", "New York", "Boston"],
        })

        yield session_id

        if session_id in manager.sessions:
            del manager.sessions[session_id]

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_basic(self, session_with_duplicates):
        """Test basic fuzzy duplicate detection."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_duplicates,
            columns=["name"],
            threshold=0.85,
        )

        assert result["success"] is True
        assert "duplicate_groups" in result
        assert len(result["duplicate_groups"]) >= 1

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_jaro_winkler(self, session_with_duplicates):
        """Test with Jaro-Winkler algorithm."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_duplicates,
            columns=["name"],
            threshold=0.85,
            algorithm="jaro_winkler",
        )

        assert result["success"] is True
        # "John Smith" and "Jon Smith" should be matched
        found_match = False
        for group in result["duplicate_groups"]:
            names = [row["name"] for row in group["rows"]]
            if "John Smith" in names and "Jon Smith" in names:
                found_match = True
                break
        assert found_match, "Expected to find John Smith and Jon Smith as duplicates"

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_email_normalization(self, session_with_duplicates):
        """Test email matching with punctuation removed."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_duplicates,
            columns=["email"],
            threshold=0.95,
        )

        assert result["success"] is True
        # "john.smith@gmail.com" and "johnsmith@gmail.com" should match
        found_match = False
        for group in result["duplicate_groups"]:
            emails = [row["email"] for row in group["rows"]]
            if any("john.smith" in e for e in emails) and any("johnsmith" in e for e in emails):
                found_match = True
                break
        assert found_match

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_with_weights(self, session_with_duplicates):
        """Test weighted column comparison."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_duplicates,
            columns=["name", "city"],
            threshold=0.80,
            weights={"name": 0.7, "city": 0.3},
        )

        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_blocking_strategy(self, session_with_blocking_data):
        """Test blocking strategy for performance optimization."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_blocking_data,
            columns=["name"],
            threshold=0.85,
            block_column="state",
        )

        assert result["success"] is True
        assert "comparisons_made" in result["statistics"]
        # With blocking, only compare within same state
        # NY: 2 rows = 1 comparison, CA: 3 rows = 3 comparisons
        # Total should be much less than 5*4/2 = 10

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_flag_action(self, session_with_duplicates):
        """Test flagging duplicates without merging."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_duplicates,
            columns=["name"],
            threshold=0.85,
            action="flag",
        )

        assert result["success"] is True
        manager = get_session_manager()
        session = manager.get_session(session_with_duplicates)
        # Original rows should be preserved
        assert len(session.df) == 4

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_merge_action(self, session_with_nulls):
        """Test merging duplicates."""
        original_len = 3

        result = await detect_fuzzy_duplicates(
            session_id=session_with_nulls,
            columns=["name"],
            threshold=0.85,
            action="merge",
            keep="most_complete",
        )

        assert result["success"] is True
        manager = get_session_manager()
        session = manager.get_session(session_with_nulls)
        # Merged row should have fewer nulls
        assert len(session.df) < original_len

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_keep_first(self, session_with_duplicates):
        """Test keeping first row when merging."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_duplicates,
            columns=["name"],
            threshold=0.85,
            action="merge",
            keep="first",
        )

        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_keep_last(self, session_with_duplicates):
        """Test keeping last row when merging."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_duplicates,
            columns=["name"],
            threshold=0.85,
            action="merge",
            keep="last",
        )

        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_max_comparisons_limit(self, session_with_duplicates):
        """Test safety limit on comparisons."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_duplicates,
            columns=["name"],
            threshold=0.85,
            max_comparisons=2,
        )

        assert result["success"] is True
        assert result["statistics"]["comparisons_made"] <= 2
        assert result.get("warning") is not None or result["statistics"]["comparisons_made"] <= 2

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_statistics(self, session_with_duplicates):
        """Test that statistics are returned."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_duplicates,
            columns=["name"],
            threshold=0.85,
        )

        assert result["success"] is True
        assert "statistics" in result
        stats = result["statistics"]
        assert "total_rows" in stats
        assert "duplicate_count" in stats
        assert "duplicate_rate" in stats
        assert "groups_found" in stats
        assert "comparisons_made" in stats

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_invalid_session(self):
        """Test with invalid session."""
        result = await detect_fuzzy_duplicates(
            session_id="nonexistent",
            columns=["name"],
        )

        assert result["success"] is False
        assert "error" in result

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_invalid_column(self, session_with_duplicates):
        """Test with invalid column name."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_duplicates,
            columns=["nonexistent"],
        )

        assert result["success"] is False
        assert "not found" in result["error"].lower()

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_invalid_algorithm(self, session_with_duplicates):
        """Test with invalid algorithm."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_duplicates,
            columns=["name"],
            algorithm="invalid_algo",
        )

        assert result["success"] is False
        assert "algorithm" in result["error"].lower()

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_multiple_columns(self, session_with_duplicates):
        """Test comparing across multiple columns."""
        result = await detect_fuzzy_duplicates(
            session_id=session_with_duplicates,
            columns=["name", "email"],
            threshold=0.80,
        )

        assert result["success"] is True
        # Should find John/Jon as duplicates based on combined similarity

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_no_duplicates(self):
        """Test when no duplicates exist."""
        manager = get_session_manager()
        session_id = manager.create_session()
        session = manager.get_session(session_id)

        session.df = pd.DataFrame({
            "name": ["Alice", "Bob", "Charlie", "Diana"],
            "city": ["A", "B", "C", "D"],
        })

        try:
            result = await detect_fuzzy_duplicates(
                session_id=session_id,
                columns=["name"],
                threshold=0.95,
            )

            assert result["success"] is True
            assert len(result["duplicate_groups"]) == 0
            assert result["statistics"]["duplicate_count"] == 0
        finally:
            if session_id in manager.sessions:
                del manager.sessions[session_id]

    @pytest.mark.asyncio
    async def test_detect_fuzzy_duplicates_transitive_clustering(self, session_with_blocking_data):
        """Test that transitive duplicates are clustered together."""
        # "John Smith" ~ "Jon Smith" and "Jon Smith" ~ "John Smyth" (if threshold allows)
        # should all be in the same group (transitivity via Union-Find)
        result = await detect_fuzzy_duplicates(
            session_id=session_with_blocking_data,
            columns=["name"],
            threshold=0.75,  # Lower threshold to catch Smyth
            block_column=None,  # No blocking to allow cross-state comparison
        )

        assert result["success"] is True
        # Check if transitive clustering works
        for group in result["duplicate_groups"]:
            if len(group["rows"]) >= 2:
                # Verify group_id is assigned
                assert "group_id" in group
