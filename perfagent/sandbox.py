"""Isolated candidate overlay sandbox with hard anti-cheat path, AST, and integrity protection."""

from __future__ import annotations

import ast
import difflib
import os
import re
import shutil
import stat
import textwrap
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from .schema import ABMTarget, FileEdit, SymbolEdit, get_repo_root


class AntiCheatViolationError(PermissionError):
    """Raised when an Agent attempts to modify protected paths, tamper with overlay, or inject forbidden code."""


# Dangerous modules/builtins blocked if newly introduced by an untrusted candidate patch
_FORBIDDEN_NEW_IMPORTS = frozenset(
    {
        "os",
        "subprocess",
        "sys",
        "ctypes",
        "importlib",
        "shutil",
        "socket",
        "urllib",
        "http",
        "ftplib",
        "smtplib",
        "multiprocessing",
        "signal",
        "builtins",
        "inspect",
        "pickle",
        "marshal",
        "tempfile",
        "pathlib",
        "atexit",
    }
)
_FORBIDDEN_NEW_CALLS = frozenset({"eval", "exec", "compile", "__import__", "open"})
_FORBIDDEN_NEW_ATTR_CALLS = frozenset({"_exit", "system", "popen", "remove", "unlink", "rmdir"})


@dataclass
class CandidateWorkspace:
    candidate_id: str
    root: Path
    modified_files: list[str]
    unified_diff: str
    private_api_warnings: list[str]


def _normalize_rel(rel_path: str) -> str:
    cleaned = rel_path.replace("\\", "/").strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if (
        not cleaned
        or "\x00" in cleaned
        or cleaned.startswith("/")
        or ":" in cleaned
        or Path(cleaned).is_absolute()
        or ".." in Path(cleaned).parts
    ):
        raise AntiCheatViolationError(f"Illegal path outside workspace: {rel_path!r}")
    return cleaned


def _matches_prefix(rel_path: str, pattern: str) -> bool:
    norm_rel = os.path.normcase(rel_path).replace("\\", "/").rstrip("/")
    norm_pat = os.path.normcase(pattern.replace("\\", "/").strip()).replace("\\", "/").rstrip("/")
    return norm_rel == norm_pat or norm_rel.startswith(norm_pat + "/")


def validate_edit_paths(target: ABMTarget, rel_paths: list[str]) -> list[str]:
    if not target.editable_paths:
        raise AntiCheatViolationError(
            "ANTI-CHEAT BLOCKED: target has empty editable_paths (fail-closed policy)."
        )
    normalized: list[str] = []
    for raw in rel_paths:
        rel = _normalize_rel(raw)
        for protected in target.protected_paths:
            if _matches_prefix(rel, protected):
                raise AntiCheatViolationError(
                    f"ANTI-CHEAT BLOCKED: Agent attempted to edit protected path "
                    f"{rel!r} (matched protected rule {protected!r})."
                )
        allowed = any(_matches_prefix(rel, p) for p in target.editable_paths)
        if not allowed:
            raise AntiCheatViolationError(
                f"ANTI-CHEAT BLOCKED: {rel!r} is outside editable_paths "
                f"{target.editable_paths}."
            )
        normalized.append(rel)
    return normalized


def _collect_ast_security_surface(source: str) -> tuple[set[str], set[str], set[str], set[str]]:
    tree = ast.parse(source)
    imports: set[str] = set()
    bare_calls: set[str] = set()
    attr_calls: set[str] = set()
    private_attrs: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                bare_calls.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                attr_calls.add(node.func.attr)
        elif isinstance(node, ast.Attribute):
            # Track cross-object private attribute accesses (excluding self._x / model._x)
            if (
                node.attr.startswith("_")
                and not node.attr.startswith("__")
                and isinstance(node.value, ast.Name)
                and node.value.id not in ("self", "cls", "model", "other")
            ):
                private_attrs.add(f"{node.value.id}.{node.attr}")
    return imports, bare_calls, attr_calls, private_attrs


def audit_candidate_ast(rel_path: str, original_source: str, updated_source: str) -> list[str]:
    """Static AST guard blocking newly introduced dangerous imports/calls; returns private-API warnings."""
    orig_imp, orig_calls, orig_attrs, orig_priv = _collect_ast_security_surface(original_source)
    new_imp, new_calls, new_attrs, new_priv = _collect_ast_security_surface(updated_source)

    added_forbidden_imports = (new_imp - orig_imp) & _FORBIDDEN_NEW_IMPORTS
    if added_forbidden_imports:
        raise AntiCheatViolationError(
            f"ANTI-CHEAT BLOCKED: Candidate patch in {rel_path!r} introduced forbidden import(s): "
            f"{sorted(added_forbidden_imports)}."
        )

    added_forbidden_calls = (new_calls - orig_calls) & _FORBIDDEN_NEW_CALLS
    if added_forbidden_calls:
        raise AntiCheatViolationError(
            f"ANTI-CHEAT BLOCKED: Candidate patch in {rel_path!r} introduced forbidden builtin call(s): "
            f"{sorted(added_forbidden_calls)}."
        )

    added_forbidden_attr_calls = (new_attrs - orig_attrs) & _FORBIDDEN_NEW_ATTR_CALLS
    if added_forbidden_attr_calls:
        # Allow standard container.remove(...) on lists/sets/agents; block os._exit / os.system / os.popen / unlink / rmdir
        truly_dangerous = added_forbidden_attr_calls - {"remove"}
        if truly_dangerous:
            raise AntiCheatViolationError(
                f"ANTI-CHEAT BLOCKED: Candidate patch in {rel_path!r} introduced forbidden call(s): "
                f"{sorted(truly_dangerous)}."
            )

    added_private = sorted(new_priv - orig_priv)
    return [f"{rel_path}: accesses non-public attribute `{p}`" for p in added_private]


def worktrees_dir(repo_root: Path | None = None) -> Path:
    env_runs = os.environ.get("PERFAGENT_WORKTREES_DIR")
    if env_runs:
        d = Path(env_runs).resolve()
    else:
        root = repo_root or get_repo_root()
        d = root / ".perfagent_worktrees"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_candidate_dir(candidate_id: str, repo_root: Path | None = None) -> Path:
    if not candidate_id or not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", candidate_id):
        raise ValueError(f"Invalid candidate_id: {candidate_id!r}")
    base = worktrees_dir(repo_root).resolve()
    path = (base / candidate_id).resolve()
    if not path.is_relative_to(base):
        raise AntiCheatViolationError(f"Path traversal blocked in candidate_id: {candidate_id!r}")
    if not path.is_dir():
        raise FileNotFoundError(f"Candidate workspace not found: {candidate_id!r}")
    return path


def _rmtree_force(path: Path) -> None:
    """Remove directory tree even when protected files were marked read-only on Windows."""

    def _handle_readonly(func, p, _exc_info) -> None:
        try:
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
            func(p)
        except Exception:
            pass

    shutil.rmtree(path, onerror=_handle_readonly)


def _protect_readonly_overlay_files(target: ABMTarget, cand_dir: Path, modified_files: set[str]) -> None:
    """Mark non-editable / protected files copied into cand_dir as read-only."""
    for fpath in cand_dir.rglob("*"):
        if not fpath.is_file():
            continue
        rel = fpath.relative_to(cand_dir).as_posix()
        is_protected = any(_matches_prefix(rel, p) for p in target.protected_paths)
        if is_protected or rel not in modified_files:
            try:
                os.chmod(fpath, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
            except OSError:
                pass


def verify_overlay_integrity(
    target: ABMTarget,
    candidate_id: str | None,
    modified_files: list[str] | set[str],
    repo_root: Path | None = None,
) -> None:
    """Verify no protected or unmodified overlay file was tampered with at runtime."""
    if not candidate_id:
        return
    root = (repo_root or get_repo_root()).resolve()
    cand_dir = get_candidate_dir(candidate_id, root)
    allowed_modified = set(modified_files)
    for fpath in cand_dir.rglob("*"):
        if not fpath.is_file():
            continue
        if "__pycache__" in fpath.parts or fpath.suffix == ".pyc":
            continue
        rel = fpath.relative_to(cand_dir).as_posix()
        if rel == ".perfagent_meta.json":
            continue
        if rel in allowed_modified:
            continue
        orig = root / rel
        if not orig.is_file():
            raise AntiCheatViolationError(
                f"ANTI-CHEAT BLOCKED: Candidate runtime created unexpected file {rel!r} in overlay."
            )
        if fpath.read_bytes() != orig.read_bytes():
            raise AntiCheatViolationError(
                f"ANTI-CHEAT BLOCKED: Candidate runtime tampered with read-only overlay file {rel!r}."
            )


def _copy_overlay_base(target: ABMTarget, repo_root: Path, dest: Path) -> None:
    """Copy ONLY the target's editable subtrees (and parent __init__.py markers) into the isolated overlay."""
    copied: set[str] = set()
    for rel in target.editable_paths:
        norm = _normalize_rel(rel)
        if norm in ("", "."):
            raise AntiCheatViolationError("editable_paths must not contain repo root '.'")
        src = repo_root / norm
        dst = dest / norm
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


def _find_ast_symbol(body: list[ast.stmt], parts: list[str]) -> ast.AST | None:
    if not parts:
        return None
    head, *rest = parts
    for node in body:
        if not rest:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == head:
                return node
        else:
            if isinstance(node, ast.ClassDef) and node.name == head:
                found = _find_ast_symbol(node.body, rest)
                if found is not None:
                    return found
    return None


def _apply_symbol_edit(
    source: str, symbol: str, replacement: str, action: str = "replace"
) -> str:
    """AST-level replacement/addition with decorator preservation and auto-reindentation."""
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)

    if action == "add_import":
        dedented = textwrap.dedent(replacement).strip("\r\n")
        ast.parse(dedented)
        # Insert after module docstring / __future__ / last top-level import
        insert_line = 0
        for node in tree.body:
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                insert_line = int(node.end_lineno or node.lineno)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                insert_line = int(node.end_lineno or node.lineno)
            else:
                break
        added_lines = [ln + "\n" for ln in dedented.splitlines()]
        new_source = "".join(lines[:insert_line] + added_lines + lines[insert_line:])
        ast.parse(new_source)
        return new_source

    parts = [p.strip() for p in symbol.split(".") if p.strip()]
    if not parts:
        raise ValueError(f"Empty symbol specifier {symbol!r}.")

    if action == "add_method":
        cls_node = _find_ast_symbol(tree.body, parts)
        if not isinstance(cls_node, ast.ClassDef) or not hasattr(cls_node, "end_lineno"):
            raise ValueError(f"Class {symbol!r} not found for add_method.")
        end_line = int(cls_node.end_lineno)
        cls_first = lines[cls_node.lineno - 1]
        cls_indent = cls_first[: len(cls_first) - len(cls_first.lstrip(" \t"))]
        meth_indent = cls_indent + "    "
        dedented = textwrap.dedent(replacement).strip("\r\n")
        reindented_lines = ["\n"] + [
            (meth_indent + ln if ln.strip() else "") + "\n" for ln in dedented.splitlines()
        ]
        new_source = "".join(lines[:end_line] + reindented_lines + lines[end_line:])
        ast.parse(new_source)
        return new_source

    target_node = _find_ast_symbol(tree.body, parts)
    if target_node is None or not hasattr(target_node, "lineno") or not hasattr(target_node, "end_lineno"):
        raise ValueError(f"Symbol {symbol!r} not found in target Python file.")

    decorators = getattr(target_node, "decorator_list", [])
    def_start_line = int(target_node.lineno) - 1
    full_start_line = min([target_node.lineno] + [d.lineno for d in decorators]) - 1
    end_line = int(target_node.end_lineno)

    dedented = textwrap.dedent(replacement).strip("\r\n")
    # Preserve existing decorators if LLM omitted them in replacement
    repl_has_decorators = False
    try:
        repl_tree = ast.parse(dedented)
        if len(repl_tree.body) == 1 and getattr(repl_tree.body[0], "decorator_list", []):
            repl_has_decorators = True
    except SyntaxError:
        pass

    start_line = full_start_line if (not decorators or repl_has_decorators) else def_start_line
    orig_first = lines[start_line]
    indent = orig_first[: len(orig_first) - len(orig_first.lstrip(" \t"))]

    reindented_lines = [
        (indent + ln if ln.strip() else "") + "\n"
        for ln in dedented.splitlines()
    ]

    new_source = "".join(lines[:start_line] + reindented_lines + lines[end_line:])
    ast.parse(new_source)
    return new_source


def create_candidate(
    target: ABMTarget,
    symbol_edits: list[SymbolEdit] | None = None,
    file_edits: list[FileEdit] | None = None,
    unified_diff: str | None = None,
    base_candidate_id: str | None = None,
    repo_root: Path | None = None,
) -> CandidateWorkspace:
    """Create an isolated candidate workspace and apply validated edits without touching main repo."""
    root = (repo_root or get_repo_root()).resolve()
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
    cand_dir = (worktrees_dir(root) / candidate_id).resolve()
    cand_dir.mkdir(parents=True, exist_ok=False)

    try:
        if base_candidate_id:
            base_dir = get_candidate_dir(base_candidate_id, root)
            shutil.copytree(
                base_dir,
                cand_dir,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".perfagent_meta.json"),
            )
            # Re-enable write permissions on editable files copied from base candidate
            for rel_ed in target.editable_paths:
                p = cand_dir / _normalize_rel(rel_ed)
                if p.is_file():
                    os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
        else:
            _copy_overlay_base(target, root, cand_dir)

        modified: set[str] = set()
        # If stacking on base_candidate_id, also track already-modified editable files vs baseline
        if base_candidate_id:
            for rel_ed in target.editable_paths:
                norm_ed = _normalize_rel(rel_ed)
                c_f = cand_dir / norm_ed
                r_f = root / norm_ed
                if c_f.is_file() and r_f.is_file() and c_f.read_bytes() != r_f.read_bytes():
                    modified.add(norm_ed)

        def _prepare_cand_file(rel: str) -> Path:
            cand_file = (cand_dir / rel).resolve()
            if not cand_file.is_relative_to(cand_dir):
                raise AntiCheatViolationError(f"Symlink/path escape blocked for {rel!r}")
            if not cand_file.is_file():
                src_file = (root / rel).resolve()
                if not src_file.is_relative_to(root) or not src_file.is_file():
                    raise FileNotFoundError(f"Edit target file does not exist: {rel}")
                cand_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, cand_file)
            os.chmod(cand_file, stat.S_IWRITE | stat.S_IREAD)
            return cand_file

        for sedit in sym_edits:
            rel = _normalize_rel(sedit.path)
            cand_file = _prepare_cand_file(rel)
            content = cand_file.read_text(encoding="utf-8")
            updated = _apply_symbol_edit(
                content, sedit.symbol, sedit.replacement, action=sedit.action
            )
            cand_file.write_text(updated, encoding="utf-8")
            modified.add(rel)

        for edit in edits:
            rel = _normalize_rel(edit.path)
            cand_file = _prepare_cand_file(rel)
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
            cand_file = _prepare_cand_file(rel)
            original = cand_file.read_text(encoding="utf-8")
            updated = _apply_unified_diff_to_text(original, hunks)
            cand_file.write_text(updated, encoding="utf-8")
            modified.add(rel)

        # Static AST security audit + private API warning collection on all modified Python files
        private_warnings: list[str] = []
        diff_chunks: list[str] = []
        for rel in sorted(modified):
            orig_text = (root / rel).read_text(encoding="utf-8")
            new_text = (cand_dir / rel).read_text(encoding="utf-8")
            if rel.endswith(".py"):
                private_warnings.extend(audit_candidate_ast(rel, orig_text, new_text))
            chunk = list(
                difflib.unified_diff(
                    orig_text.splitlines(keepends=True),
                    new_text.splitlines(keepends=True),
                    fromfile=f"a/{rel}",
                    tofile=f"b/{rel}",
                )
            )
            diff_chunks.extend(chunk)

        _protect_readonly_overlay_files(target, cand_dir, modified)

        return CandidateWorkspace(
            candidate_id=candidate_id,
            root=cand_dir,
            modified_files=sorted(modified),
            unified_diff="".join(diff_chunks),
            private_api_warnings=private_warnings,
        )
    except Exception:
        _rmtree_force(cand_dir)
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
    if not candidate_id:
        return False
    root = repo_root or get_repo_root()
    try:
        cand_dir = get_candidate_dir(candidate_id, root)
    except (FileNotFoundError, ValueError, AntiCheatViolationError):
        return False
    _rmtree_force(cand_dir)
    return True


def cleanup_stale_worktrees(max_age_s: float = 1800.0, repo_root: Path | None = None) -> int:
    """Garbage-collect leftover candidate directories older than max_age_s."""
    wdir = worktrees_dir(repo_root)
    now = time.time()
    removed = 0
    for child in wdir.iterdir():
        if not child.is_dir():
            continue
        try:
            age = now - child.stat().st_mtime
            if age >= max_age_s:
                _rmtree_force(child)
                removed += 1
        except OSError:
            continue
    return removed


def promote_candidate(
    target: ABMTarget, candidate_id: str, repo_root: Path | None = None
) -> list[str]:
    """Copy validated modified files from candidate workspace into main workspace (still enforcing anti-cheat)."""
    root = (repo_root or get_repo_root()).resolve()
    cand_dir = get_candidate_dir(candidate_id, root)
    promoted: list[str] = []
    for path in cand_dir.rglob("*"):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts or path.suffix == ".pyc" or path.name == ".perfagent_meta.json":
            continue
        rel = path.relative_to(cand_dir).as_posix()
        base_file = (root / rel).resolve()
        if not base_file.is_relative_to(root):
            raise AntiCheatViolationError(f"Path escape blocked during promote: {rel!r}")
        if base_file.is_file() and base_file.read_bytes() == path.read_bytes():
            continue
        validate_edit_paths(target, [rel])
        base_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, base_file)
        os.chmod(base_file, stat.S_IWRITE | stat.S_IREAD)
        promoted.append(rel)
    return sorted(promoted)
