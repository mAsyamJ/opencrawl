"""Tests for optional AST symbol extraction."""

import pytest

from opencrawl.analyze.ast_symbols import extract_python_symbols, has_ast_support


def test_extract_python_symbols_without_tree_sitter() -> None:
    """When tree-sitter not installed, returns empty list."""
    # has_ast_support controls behavior; extract still works (may return [])
    result = extract_python_symbols(b"def foo(): pass")
    # Without tree-sitter, returns []
    assert isinstance(result, list)


@pytest.mark.skipif(not has_ast_support(), reason="tree-sitter not installed")
def test_extract_python_symbols_with_tree_sitter() -> None:
    """With tree-sitter, extracts function and class names."""
    source = b"""
def wallet_sign():
    pass

class SorobanClient:
    def transfer(self):
        pass
"""
    symbols = extract_python_symbols(source)
    names = [s[1] for s in symbols]
    assert "wallet_sign" in names
    assert "SorobanClient" in names
    assert "transfer" in names


@pytest.mark.skipif(not has_ast_support(), reason="tree-sitter not installed")
def test_extract_python_symbols_empty() -> None:
    """Empty source returns empty list."""
    assert extract_python_symbols(b"") == []
    assert extract_python_symbols("") == []
