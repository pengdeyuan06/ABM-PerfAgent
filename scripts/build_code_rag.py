"""AST-based Repository Code Chunker for Layer-2 ABM Code RAG.

Slices target source files into self-contained `## Symbol:` chunks preserving top-level
imports, class inheritance (`ClassName(BaseClass)`), and decorators so Dify chunking
by `## ` never truncates methods or drops class context.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "knowledge_base" / "02_repo_code_chunks"

TARGETS_TO_CHUNK = {
    "pams_code_chunks.md": {
        "title": "PAMS Financial ABM Source Code Chunks (Layer 2 Code RAG)",
        "files": [
            ("Environment (Editable Adapter)", "benchmarks/pams_abm/adapter.py"),
            ("Environment (Upstream OrderBook - Read-Only Reference)", "vendor/pams/pams/order_book.py"),
            ("Environment (Upstream Market - Read-Only Reference)", "vendor/pams/pams/market.py"),
            ("Agent Decision (Upstream FCNAgent - Read-Only Reference)", "vendor/pams/pams/agents/fcn_agent.py"),
        ],
    },
    "mesa_code_chunks.md": {
        "title": "Mesa Spatial ABM Source Code Chunks (Layer 2 Code RAG)",
        "files": [
            ("Agent & Spatial Environment (Editable Model)", "benchmarks/mesa_abm/model.py"),
        ],
    },
}


def _base_names(cls_node: ast.ClassDef) -> list[str]:
    names: list[str] = []
    for base in cls_node.bases:
        if isinstance(base, ast.Name):
            names.append(base.id)
        elif isinstance(base, ast.Attribute):
            names.append(base.attr)
    return names


def chunk_python_file(label: str, rel_path: str) -> list[str]:
    full_path = REPO_ROOT / rel_path
    if not full_path.is_file():
        return []
    src = full_path.read_text(encoding="utf-8")
    lines = src.splitlines()
    tree = ast.parse(src, filename=rel_path)

    import_lines = [
        "\n".join(lines[n.lineno - 1 : n.end_lineno])
        for n in tree.body
        if isinstance(n, (ast.Import, ast.ImportFrom))
    ]
    imports_header = "\n".join(import_lines)

    chunks: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            bases = ", ".join(_base_names(node)) or "object"
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    start = min([item.lineno] + [d.lineno for d in item.decorator_list]) - 1
                    snippet = "\n".join(lines[start : item.end_lineno])
                    header_imports = f"# Module imports:\n{imports_header}\n\n" if imports_header else ""
                    chunks.append(
                        f"## Symbol: `{node.name}.{item.name}` (`{rel_path}:{start + 1}-{item.end_lineno}`)\n"
                        f"- **Layer**: {label} | **Class**: `{node.name}({bases})`\n"
                        f"```python\n{header_imports}{snippet}\n```\n"
                    )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start = min([node.lineno] + [d.lineno for d in node.decorator_list]) - 1
            snippet = "\n".join(lines[start : node.end_lineno])
            header_imports = f"# Module imports:\n{imports_header}\n\n" if imports_header else ""
            chunks.append(
                f"## Symbol: `{node.name}` (`{rel_path}:{start + 1}-{node.end_lineno}`)\n"
                f"- **Layer**: {label} | **Top-level function**\n"
                f"```python\n{header_imports}{snippet}\n```\n"
            )
    return chunks


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for out_name, spec in TARGETS_TO_CHUNK.items():
        parts = [f"# {spec['title']}\n"]
        for label, rel in spec["files"]:
            parts.extend(chunk_python_file(label, rel))
        out_path = OUT_DIR / out_name
        out_path.write_text("\n".join(parts), encoding="utf-8")
        print(f"Wrote {out_path.relative_to(REPO_ROOT).as_posix()} ({out_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
