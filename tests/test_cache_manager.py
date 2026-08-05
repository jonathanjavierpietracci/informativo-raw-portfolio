"""Tests para cache_manager.py — cache unificado classification/preview/query."""

import sys
import os
import time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Use a temp cache file so we don't corrupt the real one
import cache_manager as cm
cm.CACHE_PATH = "/tmp/test_article_cache.json"

# Clean slate
cm.clear()


def setup_function():
    """Reset cache before each test."""
    cm.clear()


# ══════════════════════════════════════════════════════════════════════════════
# Classification cache
# ══════════════════════════════════════════════════════════════════════════════

def test_classification_set_get():
    cm.set_cached_classification(42, {"nivel": "localidad", "localidad": "Morón"})
    result = cm.get_cached_classification(42)
    assert result is not None
    assert result["nivel"] == "localidad"
    assert result["localidad"] == "Morón"

def test_classification_missing():
    assert cm.get_cached_classification(99999) is None

def test_classification_overwrite():
    cm.set_cached_classification(1, {"nivel": "mundo"})
    cm.set_cached_classification(1, {"nivel": "provincia", "provincia": "Córdoba"})
    result = cm.get_cached_classification(1)
    assert result["nivel"] == "provincia"


# ══════════════════════════════════════════════════════════════════════════════
# Preview cache
# ══════════════════════════════════════════════════════════════════════════════

def test_preview_set_get():
    cm.set_cached_preview(100, "Preview enriquecido de ejemplo")
    result = cm.get_cached_preview(100)
    assert result == "Preview enriquecido de ejemplo"

def test_preview_missing():
    assert cm.get_cached_preview(99999) is None

def test_preview_empty_string():
    cm.set_cached_preview(200, "")
    result = cm.get_cached_preview(200)
    assert result == ""


# ══════════════════════════════════════════════════════════════════════════════
# Query cache
# ══════════════════════════════════════════════════════════════════════════════

def test_query_set_get():
    sql = "SELECT * FROM articles WHERE source = ?"
    params = ("CLARIN",)
    expected = [{"id": 1, "title": "Test"}]
    cm.set_cached_query(sql, params, expected)
    result = cm.get_cached_query(sql, params)
    assert result == expected

def test_query_missing():
    assert cm.get_cached_query("SELECT 1", ("x",)) is None

def test_query_different_params_different_hash():
    cm.set_cached_query("SELECT * FROM articles WHERE source = ?", ("CLARIN",), [{"id": 1}])
    # Different params should not collide
    result = cm.get_cached_query("SELECT * FROM articles WHERE source = ?", ("NA",))
    assert result is None


# ══════════════════════════════════════════════════════════════════════════════
# Cache expiry (use short TTL)
# ══════════════════════════════════════════════════════════════════════════════

def test_expiry():
    """Set with very short TTL, verify it expires."""
    # Temporarily override TTL
    original_ttl = cm.DEFAULT_TTL["classification"]
    cm.DEFAULT_TTL["classification"] = 1  # 1 second
    try:
        cm.set_cached_classification(500, {"nivel": "test"})
        # Should still be there
        assert cm.get_cached_classification(500) is not None
        # Wait for expiry
        time.sleep(1.1)
        assert cm.get_cached_classification(500) is None
    finally:
        cm.DEFAULT_TTL["classification"] = original_ttl


# ══════════════════════════════════════════════════════════════════════════════
# clean_expired
# ══════════════════════════════════════════════════════════════════════════════

def test_clean_expired():
    original_ttl = cm.DEFAULT_TTL["classification"]
    cm.DEFAULT_TTL["classification"] = 1
    try:
        cm.set_cached_classification(600, {"nivel": "test"})
        time.sleep(1.1)
        cleaned = cm.clean_expired()
        assert cleaned >= 1
        assert cm.get_cached_classification(600) is None
    finally:
        cm.DEFAULT_TTL["classification"] = original_ttl

def test_clean_expired_none():
    """No expired entries → cleaned = 0."""
    cleaned = cm.clean_expired()
    assert cleaned == 0


# ══════════════════════════════════════════════════════════════════════════════
# cache_stats
# ══════════════════════════════════════════════════════════════════════════════

def test_cache_stats():
    cm.set_cached_classification(1, {"nivel": "test"})
    stats = cm.cache_stats()
    assert "classification" in stats
    assert stats["classification"]["count"] >= 1
    assert stats["total_entries"] >= 1

def test_cache_stats_empty():
    """After clearing, stats should show 0 entries."""
    cm.clear()
    stats = cm.cache_stats()
    assert stats["total_entries"] == 0
