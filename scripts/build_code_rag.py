"""AST-based Repository Code Chunker for Layer-2 ABM Code RAG.

Slices PAMS and Mesa target source files into clean, self-contained Markdown
sections categorized by ABM architectural layer (Agent / Environment / Scheduler)
so Dify RAG retrieves exact source context without leaking optimization answers.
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


def chunk_python_file(label: str, rel_path: str) -> list[str]:
    full_path = REPO_ROOT / rel_path
    src = full_path.read_text(encoding="utf-8")
    lines = src.splitlines()
    tree = ast.parse(src, filename=rel_path)

    chunks: list[str] = [
        f"## File: `{rel_path}` ({label})\n",
    ]
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            chunks.append(
                f"### Class `{node.name}` (`{rel_path}:{node.lineno}-{node.end_lineno}`)\n"
            )
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    snippet = "\n".join(lines[item.lineno - 1 : item.end_lineno])
                    chunks.append(
                        f"#### Method `{node.name}.{item.name}` (`{rel_path}:{item.lineno}-{item.end_lineno}`)\n"
                        f"```python\n{snippet}\n```\n"
                    )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            snippet = "\n".join(lines[node.lineno - 1 : node.end_lineno])
            chunks.append(
                f"### Function `{node.name}` (`{rel_path}:{node.lineno}-{node.end_lineno}`)\n"
                f"```python\n{snippet}\n```\n"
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
