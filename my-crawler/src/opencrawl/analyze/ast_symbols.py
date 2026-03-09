"""Optional AST symbol extraction via tree-sitter. No-op when tree-sitter is not installed."""

from __future__ import annotations


def has_ast_support() -> bool:
    """Return True if tree-sitter is available."""
    try:
        import tree_sitter_python  # noqa: F401
        from tree_sitter import Language  # noqa: F401
        return True
    except ImportError:
        return False


def extract_python_symbols(source: bytes | str) -> list[tuple[str, str]]:
    """Extract (type, name) for function_definition and class_definition.

    Returns empty list when tree-sitter is not available.
    """
    try:
        import tree_sitter_python
        from tree_sitter import Language, Parser
    except ImportError:
        return []

    if isinstance(source, str):
        source = source.encode("utf-8", errors="replace")

    try:
        lang = Language(tree_sitter_python.language())
        parser = Parser(lang)
        tree = parser.parse(source)
    except Exception:
        return []

    symbols: list[tuple[str, str]] = []

    def walk(node: object) -> None:
        # Avoid type checker issues with dynamic node types
        type_name = getattr(node, "type", None)
        name_node = getattr(node, "child_by_field_name", lambda _: None)("name")
        children = getattr(node, "children", [])
        if type_name == "function_definition" and name_node is not None:
            name = source[
                getattr(name_node, "start_byte", 0) : getattr(name_node, "end_byte", 0)
            ].decode("utf-8", errors="replace")
            symbols.append(("function", name))
        elif type_name == "class_definition" and name_node is not None:
            name = source[
                getattr(name_node, "start_byte", 0) : getattr(name_node, "end_byte", 0)
            ].decode("utf-8", errors="replace")
            symbols.append(("class", name))
        for c in children:
            walk(c)

    walk(tree.root_node)
    return symbols
