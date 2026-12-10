"""Isolated candidate overlay sandbox with hard anti-cheat path protection."""

from __future__ import annotations

import ast
import difflib
import os
import re
import shutil
import textwrap
import uuid
from dataclasses import dataclass
from pathlib import Path

from .schema import ABMTarget, FileEdit, SymbolEdit, get_repo_root


class AntiCheatViolationError(PermissionError):
    """Raised when an Agent attempts to modify protected reference/verifier paths."""


@dataclass
class CandidateWorkspace:
    candidate_id: str
    root: Path
    modified_files: list[str]
    unified_diff: str


def _normalize_rel(rel_path: str) -> str:
    cleaned = rel_path.replace("\\", "/").strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned or cleaned.startswith("/") or ".." in Path(cleaned).parts:
        raise AntiCheatViolationError(f"Illegal path outside workspace: {rel_path!r}")
    return cleaned


def _matches_prefix(rel_path: str, pattern: str) -> bool:
    norm_pat = pattern.replace("\\", "/").strip().rstrip("/")
    return rel_path == norm_pat or rel_path.startswith(norm_pat + "/")


def validate_edit_paths(target: ABMTarget, rel_paths: list[str]) -> list[str]:
    normalized: list[str] = []
    for raw in rel_paths:
        rel = _normalize_rel(raw)
        for protected in target.protected_paths:
            if _matches_prefix(rel, protected):
                raise AntiCheatViolationError(
                    f"ANTI-CHEAT BLOCKED: Agent attempted to edit protected path "
                    f"{rel!r} (matched protected rule {protected!r})."
                )
        if target.editable_paths:
            allowed = any(_matches_prefix(rel, p) for p in target.editable_paths)
            if not allowed:
                raise AntiCheatViolationError(
                    f"ANTI-CHEAT BLOCKED: {rel!r} is outside editable_paths "
                    f"{target.editable_paths}."
                )
        normalized.append(rel)
    return normalized


def worktrees_dir(repo_root: Path | None = None) -> Path:
    root = repo_root or get_repo_root()
    d = root / ".perfagent_worktrees"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_candidate_dir(candidate_id: str, repo_root: Path | None = None) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", candidate_id):
        raise ValueError(f"Invalid candidate_id: {candidate_id!r}")
    path = worktrees_dir(repo_root) / candidate_id
    if not path.is_dir():
        raise FileNotFoundError(f"Candidate workspace not found: {candidate_id!r}")
    return path


def _copy_overlay_base(target: ABMTarget, repo_root: Path, dest: Path) -> None:
    """Copy ONLY the target's editable subtrees (and parent __init__.py markers) into the isolated overlay.

    Never copies repo root '.', '.git', '.venv', or '.perfagent_worktrees', ensuring <10ms setup
    and strict physical isolation from protected files.
    """
    copied: set[str] = set()
    for rel in target.editable_paths:
        norm = _normalize_rel(rel)
        if norm in ("", "."):
            raise AntiCheatViolationError("editable_paths must not contain repo root '.'")
        src = repo_root / norm
        dst = dest / norm
        # Copy sibling modules within the same immediate package directory? No — keep protected
        # sibling modules in repo_root and use namespace/package path resolution by copying only
        # parent package __init__.py + non-protected files needed for package import!
        # Wait: in Python, once a package dir exists earlier on sys.path (cand_dir/benchmarks/pams_abm),
        # Python resolves sibling imports (like runner.py) from THAT package dir unless __path__ is extended.
        # Therefore copy the immediate package directory containing the editable file (excluding caches)
        # while STILL strictly blocking any edits to protected_paths via validate_edit_paths().
        pkg_dir = src.parent if src.is_file() else src
        pkg_rel = pkg_dir.relative_to(repo_root).as_posix()
        if pkg_rel not in copied and pkg_rel not in ("", "."):
            shutil.copytree(
                pkg_dir,
                dest / pkg_rel,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(
                    "__pycache__", "*.pyc", ".pytest_cache", ".git", ".venv", ".perfagent_worktrees"
                ),
            )
            copied.add(pkg_rel)
            # Ensure ancestor packages up to repo_root have their __init__.py copied so imports resolve
            cur = pkg_dir.parent
            while cur != repo_root and repo_root in cur.parents:
                init_src = cur / "__init__.py"
                cur_rel = cur.relative_to(repo_root).as_posix()
                init_dst = dest / cur_rel / "__init__.py"
                if init_src.is_file() and not init_dst.exists():
                    init_dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(init_src, init_dst)
                cur = cur.parent
        elif src.is_file() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


def _apply_unified_diff_to_text(original: str, hunk_lines: list[str]) -> str:
    """Apply standard unified diff hunks to original file text (pure Python, no external patch.exe)."""
    orig_lines = original.splitlines(keepends=True)
    out: list[str] = []
    orig_idx = 0
    i = 0
    hunk_header = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

    while i < len(hunk_lines):
        line = hunk_lines[i]
        m = hunk_header.match(line)
        if not m:
            i += 1
            continue
        old_start = max(int(m.group(1)) - 1, 0)
        if old_start < orig_idx:
            raise ValueError("Overlapping diff hunks")
        out.extend(orig_lines[orig_idx:old_start])
        orig_idx = old_start
        i += 1
        while i < len(hunk_lines) and not hunk_lines[i].startswith("@@ "):
            hl = hunk_lines[i]
            if hl.startswith(" "):
                expected = hl[1:]
                if orig_idx >= len(orig_lines) or orig_lines[orig_idx].rstrip("\r\n") != expected.rstrip("\r\n"):
                    raise ValueError(f"Diff context mismatch at line {orig_idx + 1}: expected {expected!r}")
                out.append(orig_lines[orig_idx])
                orig_idx += 1
            elif hl.startswith("-"):
                expected = hl[1:]
                if orig_idx >= len(orig_lines) or orig_lines[orig_idx].rstrip("\r\n") != expected.rstrip("\r\n"):
                    raise ValueError(f"Diff deletion mismatch at line {orig_idx + 1}: expected {expected!r}")
                orig_idx += 1
            elif hl.startswith("+"):
                added = hl[1:]
                if not added.endswith("\n"):
                    added += "\n"
                out.append(added)
            elif hl.startswith("\\ No newline"):
                pass
            i += 1

    out.extend(orig_lines[orig_idx:])
    return "".join(out)


def _parse_unified_diff(diff_text: str) -> dict[str, list[str]]:
    file_hunks: dict[str, list[str]] = {}
    current_path: str | None = None
    for line in diff_text.splitlines(keepends=True):
        if line.startswith("--- "):
            continue
        if line.startswith("+++ "):
            raw = line[4:].strip().split("\t")[0]
            if raw.startswith("b/"):
                raw = raw[2:]
            current_path = raw
            file_hunks.setdefault(current_path, [])
            continue
        if current_path is not None and (
            line.startswith("@@ ")
            or line.startswith(" ")
            or line.startswith("+")
            or line.startswith("-")
            or line.startswith("\\ No newline")
        ):
            file_hunks[current_path].append(line)
    return file_hunks


def _apply_symbol_edit(source: str, symbol: str, replacement: str) -> str:
    """Replace a top-level function, class, or Class.method by AST span with auto-reindentation."""
    tree = ast.parse(source)
    parts = [p.strip() for p in symbol.split(".") if p.strip()]
    if not parts or len(parts) > 2:
        raise ValueError(f"Unsupported symbol specifier {symbol!r}; use 'func' or 'Class.method'.")

    target_node: ast.AST | None = None
    if len(parts) == 1:
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == parts[0]:
                target_node = node
                break
    else:
        cls_name, meth_name = parts
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == cls_name:
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == meth_name:
                        target_node = item
                        break
                break

    if target_node is None or not hasattr(target_node, "lineno") or not hasattr(target_node, "end_lineno"):
        raise ValueError(f"Symbol {symbol!r} not found in target Python file.")

    # Include decorators if present
    decorators = getattr(target_node, "decorator_list", [])
    start_line = min([target_node.lineno] + [d.lineno for d in decorators]) - 1
    end_line = int(target_node.end_lineno)

    lines = source.splitlines(keepends=True)
    orig_first = lines[start_line]
    indent = orig_first[: len(orig_first) - len(orig_first.lstrip(" \t"))]

    dedented = textwrap.dedent(replacement).strip("\r\n")
    reindented_lines = [
        (indent + ln if ln.strip() else "") + "\n"
        for ln in dedented.splitlines()
    ]

    new_source = "".join(lines[:start_line] + reindented_lines + lines[end_line:])
    # Validate syntax immediately before returning
    ast.parse(new_source)
    return new_source


def create_candidate(
    target: ABMTarget,
    symbol_edits: list[SymbolEdit] | None = None,
    file_edits: list[FileEdit] | None = None,
    unified_diff: str | None = None,
    repo_root: Path | None = None,
) -> CandidateWorkspace:
    """Create an isolated candidate workspace and apply validated edits without touching main repo."""
    root = repo_root or get_repo_root()
    sym_edits = symbol_edits or []
    edits = file_edits or []
    parsed_diff = _parse_unified_diff(unified_diff) if unified_diff else {}

    if not sym_edits and not edits and not parsed_diff:
        raise ValueError(
            "Provide at least one item in symbol_edits, file_edits, or a non-empty unified_diff."
        )

    all_paths = [e.path for e in sym_edits] + [e.path for e in edits] + list(parsed_diff.keys())
    validate_edit_paths(target, all_paths)

    candidate_id = f"{target.name}-{uuid.uuid4().hex[:8]}"
    cand_dir = worktrees_dir(root) / candidate_id
    cand_dir.mkdir(parents=True, exist_ok=False)

    try:
        _copy_overlay_base(target, root, cand_dir)
        modified: set[str] = set()

        for sedit in sym_edits:
            rel = _normalize_rel(sedit.path)
            cand_file = cand_dir / rel
            if not cand_file.is_file():
                src_file = root / rel
                if not src_file.is_file():
                    raise FileNotFoundError(f"Edit target file does not exist: {rel}")
                cand_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, cand_file)
            content = cand_file.read_text(encoding="utf-8")
            updated = _apply_symbol_edit(content, sedit.symbol, sedit.replacement)
            cand_file.write_text(updated, encoding="utf-8")
            modified.add(rel)

        for edit in edits:
            rel = _normalize_rel(edit.path)
            cand_file = cand_dir / rel
            if not cand_file.is_file():
                src_file = root / rel
                if not src_file.is_file():
                    raise FileNotFoundError(f"Edit target file does not exist: {rel}")
                cand_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, cand_file)
            content = cand_file.read_text(encoding="utf-8")
            if edit.target not in content:
                raise ValueError(
                    f"Target snippet not found in {rel!r}. Ensure exact whitespace match."
                )
            updated = content.replace(edit.target, edit.replacement, 1)
            cand_file.write_text(updated, encoding="utf-8")
            modified.add(rel)

        for raw_path, hunks in parsed_diff.items():
            rel = _normalize_rel(raw_path)
            cand_file = cand_dir / rel
            if not cand_file.is_file():
                src_file = root / rel
                if not src_file.is_file():
                    raise FileNotFoundError(f"Diff target file does not exist: {rel}")
                cand_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, cand_file)
            original = cand_file.read_text(encoding="utf-8")
            updated = _apply_unified_diff_to_text(original, hunks)
            cand_file.write_text(updated, encoding="utf-8")
            modified.add(rel)

        diff_chunks: list[str] = []
        for rel in sorted(modified):
            orig_lines = (root / rel).read_text(encoding="utf-8").splitlines(keepends=True)
            new_lines = (cand_dir / rel).read_text(encoding="utf-8").splitlines(keepends=True)
            chunk = list(
                difflib.unified_diff(
                    orig_lines,
                    new_lines,
                    fromfile=f"a/{rel}",
                    tofile=f"b/{rel}",
                )
            )
            diff_chunks.extend(chunk)

        return CandidateWorkspace(
            candidate_id=candidate_id,
            root=cand_dir,
            modified_files=sorted(modified),
            unified_diff="".join(diff_chunks),
        )
    except Exception:
        shutil.rmtree(cand_dir, ignore_errors=True)
        raise


def build_subprocess_env(
    target: ABMTarget,
    candidate_id: str | None = None,
    repo_root: Path | None = None,
) -> dict[str, str]:
    """Build deterministic subprocess env with candidate overlay shadowing baseline Python modules."""
    root = repo_root or get_repo_root()
    env = os.environ.copy()
    env["PYTHONHASHSEED"] = "0"
    env["OMP_NUM_THREADS"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    env["NUMEXPR_NUM_THREADS"] = "1"

    py_paths: list[str] = []
    if candidate_id is not None:
        cand_dir = get_candidate_dir(candidate_id, root)
        for entry in target.pythonpath_entries:
            cand_entry = cand_dir / _normalize_rel(entry)
            if cand_entry.exists():
                py_paths.append(str(cand_entry))
        py_paths.append(str(cand_dir))

    for entry in target.pythonpath_entries:
        base_entry = root / _normalize_rel(entry)
        if base_entry.exists():
            py_paths.append(str(base_entry))
    py_paths.append(str(root))

    existing = env.get("PYTHONPATH")
    if existing:
        py_paths.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(py_paths)
    return env


def inject_safe_path_flag(cmd: list[str]) -> list[str]:
    """Ensure Python subprocesses honor PYTHONPATH ahead of cwd via -P (Python 3.11+)."""
    if cmd and Path(cmd[0]).name.lower().startswith("python") and "-P" not in cmd[1:3]:
        return [cmd[0], "-P", *cmd[1:]]
    return cmd


def remove_candidate(candidate_id: str, repo_root: Path | None = None) -> bool:
    root = repo_root or get_repo_root()
    try:
        cand_dir = get_candidate_dir(candidate_id, root)
    except FileNotFoundError:
        return False
    shutil.rmtree(cand_dir, ignore_errors=True)
    return True


def promote_candidate(
    target: ABMTarget, candidate_id: str, repo_root: Path | None = None
) -> list[str]:
    """Copy validated modified files from candidate workspace into main workspace (still enforcing anti-cheat)."""
    root = repo_root or get_repo_root()
    cand_dir = get_candidate_dir(candidate_id, root)
    promoted: list[str] = []
    for path in cand_dir.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(cand_dir).as_posix()
        base_file = root / rel
        if base_file.is_file() and base_file.read_bytes() == path.read_bytes():
            continue
        validate_edit_paths(target, [rel])
        base_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, base_file)
        promoted.append(rel)
    return sorted(promoted)
