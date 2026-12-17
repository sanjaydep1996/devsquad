# Copyright (c) 2026 Sanjaydeep Gowrishankar. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root.

"""Merge Conflict Arena: 3-way AST merge conflict detection & semantic negotiation arbiter."""

import ast
import difflib
import pathlib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple


@dataclass
class ConflictHunk:
    """Represents a detected conflict between two agent branches."""
    file_path: str
    conflict_type: str  # 'import_collision', 'function_divergence', 'signature_mismatch', 'textual_overlap'
    symbol_name: Optional[str] = None
    agent_a_content: str = ""
    agent_b_content: str = ""
    base_content: str = ""
    suggested_resolution: str = ""


@dataclass
class NegotiationDialogue:
    """Agent negotiation dialogue turn."""
    agent: str
    avatar: str
    message: str
    action: str  # 'propose', 'accept', 'compromise', 'verify'


@dataclass
class NegotiationResult:
    """Outcome of the Merge Conflict Arena negotiation session."""
    session_id: str
    file_path: str
    status: str  # 'RESOLVED_CLEAN', 'VERIFIED_SYNTAX_OK' (parses; behaviour unchecked), 'NEEDS_REVIEW' (a side was dropped), 'MERGED_UNCHECKED', 'MANUAL_REVIEW_NEEDED'
    conflicts_detected: int
    conflicts_resolved: int
    dialogue: List[Dict[str, str]]
    resolved_code: str
    ast_valid: bool
    compromise_summary: str


class MergeConflictArena:
    """Arbitrates semantic merge conflicts between multiple agent branches."""

    def __init__(self, repo_root: Optional[pathlib.Path] = None):
        self.repo_root = repo_root.resolve() if repo_root else pathlib.Path.cwd()

    def detect_conflicts(
        self,
        file_path: str,
        base_code: str,
        agent_a_code: str,
        agent_b_code: str,
        agent_a_name: str = "Alpha BE",
        agent_b_name: str = "Beta FE",
    ) -> List[ConflictHunk]:
        """Detects textual and AST-level conflicts between two diverged versions."""
        conflicts: List[ConflictHunk] = []

        # 1. AST Analysis for Python files
        if file_path.endswith(".py"):
            ast_conflicts = self._detect_python_ast_conflicts(
                file_path, base_code, agent_a_code, agent_b_code
            )
            conflicts.extend(ast_conflicts)

        # 2. Textual overlap detection if AST didn't isolate it or for non-Python
        if not conflicts:
            text_conflicts = self._detect_textual_conflicts(
                file_path, base_code, agent_a_code, agent_b_code
            )
            conflicts.extend(text_conflicts)

        return conflicts

    def _detect_python_ast_conflicts(
        self,
        file_path: str,
        base_code: str,
        agent_a_code: str,
        agent_b_code: str,
    ) -> List[ConflictHunk]:
        """Analyzes AST definitions to find collisions in imports, classes, and functions."""
        conflicts: List[ConflictHunk] = []

        try:
            tree_base = ast.parse(base_code) if base_code.strip() else None
            tree_a = ast.parse(agent_a_code)
            tree_b = ast.parse(agent_b_code)
        except SyntaxError:
            return self._detect_textual_conflicts(file_path, base_code, agent_a_code, agent_b_code)

        def get_top_level(tree: Optional[ast.AST]) -> Dict[str, ast.AST]:
            if not tree:
                return {}
            defs = {}
            for node in tree.body:  # type: ignore
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    defs[node.name] = node
            return defs

        defs_base = get_top_level(tree_base)
        defs_a = get_top_level(tree_a)
        defs_b = get_top_level(tree_b)

        # Check overlapping modified definitions
        all_syms = set(defs_a.keys()) | set(defs_b.keys())
        for sym in all_syms:
            if sym in defs_a and sym in defs_b:
                code_a = ast.get_source_segment(agent_a_code, defs_a[sym]) or ""
                code_b = ast.get_source_segment(agent_b_code, defs_b[sym]) or ""
                code_base = (
                    ast.get_source_segment(base_code, defs_base[sym])
                    if sym in defs_base
                    else ""
                )

                if code_a != code_b and code_a != code_base and code_b != code_base:
                    # Both changed the same symbol
                    node_a = defs_a[sym]
                    node_b = defs_b[sym]

                    # Check if signature diverged
                    args_a = [arg.arg for arg in node_a.args.args] if hasattr(node_a, "args") else []
                    args_b = [arg.arg for arg in node_b.args.args] if hasattr(node_b, "args") else []

                    c_type = "signature_mismatch" if args_a != args_b else "function_divergence"
                    conflicts.append(
                        ConflictHunk(
                            file_path=file_path,
                            conflict_type=c_type,
                            symbol_name=sym,
                            agent_a_content=code_a,
                            agent_b_content=code_b,
                            base_content=code_base,
                        )
                    )

        # Check imports collision
        imports_a = self._extract_import_lines(agent_a_code)
        imports_b = self._extract_import_lines(agent_b_code)
        clashing_imports = (set(imports_a) ^ set(imports_b))
        if clashing_imports and imports_a != imports_b:
            conflicts.append(
                ConflictHunk(
                    file_path=file_path,
                    conflict_type="import_collision",
                    symbol_name="__imports__",
                    agent_a_content="\n".join(imports_a),
                    agent_b_content="\n".join(imports_b),
                    base_content="\n".join(self._extract_import_lines(base_code)),
                )
            )

        return conflicts

    def _extract_import_lines(self, code: str) -> List[str]:
        lines = []
        for line in code.splitlines():
            line_str = line.strip()
            if line_str.startswith("import ") or line_str.startswith("from "):
                lines.append(line_str)
        return sorted(list(set(lines)))

    def _detect_textual_conflicts(
        self,
        file_path: str,
        base_code: str,
        agent_a_code: str,
        agent_b_code: str,
    ) -> List[ConflictHunk]:
        """Fallback line-based 3-way conflict detector."""
        conflicts: List[ConflictHunk] = []
        if agent_a_code == agent_b_code:
            return []

        lines_base = base_code.splitlines(keepends=True)
        lines_a = agent_a_code.splitlines(keepends=True)
        lines_b = agent_b_code.splitlines(keepends=True)

        diff_a = list(difflib.unified_diff(lines_base, lines_a, n=0))
        diff_b = list(difflib.unified_diff(lines_base, lines_b, n=0))

        if diff_a and diff_b:
            conflicts.append(
                ConflictHunk(
                    file_path=file_path,
                    conflict_type="textual_overlap",
                    symbol_name="overlapping_lines",
                    agent_a_content=agent_a_code,
                    agent_b_content=agent_b_code,
                    base_content=base_code,
                )
            )
        return conflicts

    def negotiate_resolution(
        self,
        file_path: str,
        base_code: str,
        agent_a_code: str,
        agent_b_code: str,
        agent_a_name: str = "Alpha BE",
        agent_b_name: str = "Beta FE",
    ) -> NegotiationResult:
        """Merges two agents' versions of a file and says plainly what it did.

        The dialogue reports facts about the two versions (which imports, which version of a function was
        kept), never reasons the code doesn't show. When one side's change has to be dropped, the result is
        NEEDS_REVIEW and the dropped side is named. A Python result that parses is VERIFIED_SYNTAX_OK: that
        checks syntax only, not behaviour, so run the tests before committing."""
        conflicts = self.detect_conflicts(
            file_path, base_code, agent_a_code, agent_b_code, agent_a_name, agent_b_name
        )

        dialogue: List[Dict[str, str]] = []
        resolved_code = agent_a_code
        ast_valid = True
        compromises: List[str] = []
        dropped: List[str] = []   # whose changes were left out, so a person can check them

        def say(agent: str, avatar: str, message: str, action: str) -> None:
            dialogue.append({"agent": agent, "avatar": avatar, "message": message, "action": action})

        def lines(code: str) -> int:
            return len(code.splitlines())

        if not conflicts:
            changed = agent_b_name if agent_b_code != base_code else agent_a_name
            say("Apex (Lead)", "lead", f"No overlapping changes in {file_path}: only {changed} changed it, so their version is used.", "verify")
            return NegotiationResult(
                session_id=f"neg-{hash(file_path) & 0xfffffff}",
                file_path=file_path,
                status="RESOLVED_CLEAN",
                conflicts_detected=0,
                conflicts_resolved=0,
                dialogue=dialogue,
                resolved_code=agent_b_code if agent_b_code != base_code else agent_a_code,
                ast_valid=True,
                compromise_summary="Clean merge: no overlapping modifications.",
            )

        say("Apex (Lead)", "lead", f"{agent_a_name} and {agent_b_name} both changed {file_path}: {len(conflicts)} conflicting part(s).", "propose")

        merged_cleanly = 0
        for hunk in conflicts:
            if hunk.conflict_type == "import_collision":
                # Combine imports union without duplicates
                imports_a = set(self._extract_import_lines(agent_a_code))
                imports_b = set(self._extract_import_lines(agent_b_code))
                unified_imports = sorted(list(imports_a | imports_b))
                only_a, only_b = sorted(imports_a - imports_b), sorted(imports_b - imports_a)

                say(agent_a_name, "backend", "My version imports " + (", ".join(f"`{i}`" for i in only_a[:3]) or "nothing the other lacks") + ".", "propose")
                say(agent_b_name, "frontend", "Mine imports " + (", ".join(f"`{i}`" for i in only_b[:3]) or "nothing the other lacks") + ".", "compromise")
                say("Apex (Lead)", "lead", f"Kept all {len(unified_imports)} distinct import lines from both versions, sorted. "
                    f"The rest of the file starts from {agent_a_name}'s version.", "accept")

                # Reconstruct code with unified imports. Start from the merge so far, not agent A's file,
                # or a function version kept above would silently be undone.
                body_lines = [
                    l for l in resolved_code.splitlines()
                    if not (l.strip().startswith("import ") or l.strip().startswith("from "))
                ]
                resolved_code = "\n".join(unified_imports) + "\n\n" + "\n".join(body_lines).lstrip()
                compromises.append(f"Kept every import from {agent_a_name} and {agent_b_name}")
                merged_cleanly += 1

            elif hunk.conflict_type in ("signature_mismatch", "function_divergence"):
                say(agent_a_name, "backend", f"My `{hunk.symbol_name}` is {lines(hunk.agent_a_content)} lines.", "propose")
                say(agent_b_name, "frontend", f"Mine is {lines(hunk.agent_b_content)} lines"
                    + (" and takes different arguments." if hunk.conflict_type == "signature_mismatch" else "."), "compromise")

                # The longer version is kept whole; the two are not combined
                if len(hunk.agent_b_content) > len(hunk.agent_a_content):
                    resolved_part, kept, lost = hunk.agent_b_content, agent_b_name, agent_a_name
                else:
                    resolved_part, kept, lost = hunk.agent_a_content, agent_a_name, agent_b_name
                say("Apex (Lead)", "lead", f"Kept {kept}'s `{hunk.symbol_name}` (the longer one). {lost}'s version was dropped: check it by hand.", "accept")

                if hunk.symbol_name and hunk.agent_a_content in resolved_code:
                    resolved_code = resolved_code.replace(hunk.agent_a_content, resolved_part)
                compromises.append(f"Kept {kept}'s `{hunk.symbol_name}`; {lost}'s version dropped")
                dropped.append(f"{lost}'s `{hunk.symbol_name}`")

            elif hunk.conflict_type == "textual_overlap":
                say(agent_a_name, "backend", "We both changed this file, and the lines couldn't be merged automatically.", "propose")
                kept, lost = (agent_a_name, agent_b_name) if len(agent_a_code) >= len(agent_b_code) else (agent_b_name, agent_a_name)
                say("Apex (Lead)", "lead", f"Kept {kept}'s whole file (the longer one). {lost}'s changes were dropped: check them by hand.", "accept")
                resolved_code = agent_a_code if len(agent_a_code) >= len(agent_b_code) else agent_b_code
                compromises.append(f"Kept {kept}'s whole file; {lost}'s changes dropped")
                dropped.append(f"{lost}'s changes")

        status = "NEEDS_REVIEW" if dropped else "MERGED_UNCHECKED"
        if file_path.endswith(".py"):
            try:
                ast.parse(resolved_code)
                ast_valid = True
                if not dropped:
                    status = "VERIFIED_SYNTAX_OK"
                say("Gamma QA", "qa", f"The merged {file_path} parses as Python. Only syntax was checked, not behaviour: "
                    "run the tests before committing.", "verify")
            except SyntaxError as e:
                ast_valid = False
                status = "MANUAL_REVIEW_NEEDED"
                say("Gamma QA", "qa", f"The merged file has a syntax error ({e}), so it needs fixing by hand.", "verify")
        if dropped:
            say("Apex (Lead)", "lead", "Needs review: " + "; ".join(dropped) + " didn't make it into the merge.", "verify")

        return NegotiationResult(
            session_id=f"neg-{abs(hash(file_path)) & 0xffffff}",
            file_path=file_path,
            status=status,
            conflicts_detected=len(conflicts),
            conflicts_resolved=merged_cleanly if ast_valid else 0,
            dialogue=dialogue,
            resolved_code=resolved_code,
            ast_valid=ast_valid,
            compromise_summary="; ".join(compromises) if compromises else "No changes were merged.",
        )
