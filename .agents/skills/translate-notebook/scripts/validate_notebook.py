#!/usr/bin/env python3
# pylint: skip-file
"""Validation utility for translated Jupyter notebooks."""

import argparse
import ast
import io
import json
import re
import sys
import textwrap
import tokenize


def _replace_todo_placeholders(source: str) -> str:
    """Replace bare `# TODO` expressions so incomplete lab cells parse."""
    clean = re.sub(
        r"(=\s*)#\s*TODO\b", r"\g<1>None # TODO", source, flags=re.IGNORECASE
    )
    return re.sub(
        r"(:\s*\n\s*)#\s*TODO\b",
        r"\g<1>pass # TODO",
        clean,
        flags=re.IGNORECASE,
    )


def _normalize_todo_comments(source: str) -> str:
    """Normalize `# TODO` comment text while leaving string literals intact."""
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
        out = []
        for tok in tokens:
            if tok.type == tokenize.COMMENT and re.match(
                r"^#\s*TODO\b", tok.string, re.IGNORECASE
            ):
                tok = tokenize.TokenInfo(
                    tok.type, "# TODO", tok.start, tok.end, tok.line
                )
            out.append(tok)
        return tokenize.untokenize(out)
    except (tokenize.TokenError, IndentationError):
        return re.sub(
            r"#\s*TODO\b[^\n]*", "# TODO", source, flags=re.IGNORECASE
        )


def _strip_comments_for_raw(source: str) -> str:
    """Strip Python comments without touching `#` inside string literals."""
    try:
        tokens = [
            tok
            for tok in tokenize.generate_tokens(io.StringIO(source).readline)
            if tok.type != tokenize.COMMENT
        ]
        return "\n".join(
            l.strip()
            for l in tokenize.untokenize(tokens).splitlines()
            if l.strip()
        )
    except (tokenize.TokenError, IndentationError):
        cleaned = [re.sub(r"#.*$", "", l).strip() for l in source.splitlines()]
        return "\n".join(c for c in cleaned if c)


def _filter_non_python_lines(source: str):
    """Split shell/line magics from Python lines when IPython is unavailable."""
    py_lines = []
    magic_lines = []
    in_shell_continuation = False
    for l in source.splitlines():
        stripped = l.strip()
        if in_shell_continuation:
            in_shell_continuation = stripped.endswith("\\")
            no_comment = re.sub(r"#.*$", "", l).strip()
            if no_comment:
                magic_lines.append(no_comment)
            continue
        assign_magic = re.match(r"^(\s*\w+\s*=\s*)[!%](.*)$", l)
        if stripped.startswith(("!", "%")):
            in_shell_continuation = stripped.endswith("\\")
            no_comment = re.sub(r"#.*$", "", l).strip()
            if no_comment:
                magic_lines.append(no_comment)
        elif assign_magic:
            in_shell_continuation = stripped.endswith("\\")
            py_lines.append(f"{assign_magic.group(1)}None")
            magic_lines.append(re.sub(r"#.*$", "", l).strip())
        else:
            py_lines.append(l)
    return "\n".join(py_lines), "\n".join(magic_lines)


def _check_cell_syntax(source: str, transformer=None):
    """Validate Python/IPython syntax for a code cell. Returns error or None."""
    lines = source.splitlines()
    if lines and lines[0].strip().startswith("%%"):
        magic_header = re.sub(r"#.*$", "", lines[0].strip()).strip()
        if magic_header.startswith("%%writefile") and re.search(
            r"\.py\b", magic_header
        ):
            source = textwrap.dedent("\n".join(lines[1:]))
        elif transformer:
            try:
                ast.parse(transformer.transform_cell(source))
                return None
            except Exception as e:
                return str(e)
        else:
            return None

    clean_src = _replace_todo_placeholders(source)
    try:
        if transformer:
            ast.parse(transformer.transform_cell(clean_src))
        else:
            py_src, _ = _filter_non_python_lines(clean_src)
            ast.parse(py_src)
        return None
    except Exception as e:
        return str(e)


def _normalize_code_for_comparison(source: str, transformer=None) -> str:
    """Normalize a code cell's source so only comments and docstrings are ignored.

    All executable statements, identifiers, arguments, string literals (prompts,
    dict keys/values, print strings, etc.), magic commands, and TODO placeholders
    are preserved in the normalized representation.
    """
    lines = source.splitlines()
    magic_header = ""
    if lines and lines[0].strip().startswith("%%"):
        magic_line = lines[0].strip()
        magic_header = re.sub(r"#.*$", "", magic_line).strip()
        body = "\n".join(lines[1:])
        if magic_header.startswith("%%writefile") and re.search(
            r"\.py\b", magic_header
        ):
            source = textwrap.dedent(body)
        else:
            cleaned = []
            for l in lines:
                l_no_comment = re.sub(r"(#|--).*$", "", l).strip()
                if l_no_comment:
                    cleaned.append(l_no_comment)
            return "MAGIC:\n" + "\n".join(cleaned)

    proc_lines = []
    in_shell_continuation = False
    for l in source.splitlines():
        stripped = l.strip()
        if stripped.startswith(("!", "%")) or in_shell_continuation:
            in_shell_continuation = stripped.endswith("\\")
            l = re.sub(r"#.*$", "", l).rstrip()
        proc_lines.append(l)
    clean = _normalize_todo_comments("\n".join(proc_lines))
    clean = _replace_todo_placeholders(clean)

    try:
        if transformer:
            transformed = transformer.transform_cell(clean)
            tree = ast.parse(transformed)
        else:
            py_src, extra_magics = _filter_non_python_lines(clean)
            tree = ast.parse(py_src)
            magic_header += extra_magics

        for node in ast.walk(tree):
            if isinstance(
                node,
                (
                    ast.Module,
                    ast.FunctionDef,
                    ast.AsyncFunctionDef,
                    ast.ClassDef,
                ),
            ):
                if (
                    node.body
                    and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)
                ):
                    node.body[0].value.value = "__DOCSTRING__"
        return f"AST:{magic_header}:{ast.dump(tree)}"
    except Exception:
        return f"RAW:{magic_header}:" + _strip_comments_for_raw(clean)


def validate_notebook(target_path: str, orig_path: str = None) -> bool:
    all_passed = True
    print(f"=== Validating Notebook: {target_path} ===")

    # 1. JSON parsing
    try:
        with open(target_path, encoding="utf-8") as f:
            nb = json.load(f)
        print(" [PASS] JSON syntax is valid.")
    except Exception as e:
        print(f" [FAIL] JSON parsing failed: {e}")
        return False

    # 2. nbformat schema validation
    try:
        import nbformat

        nb_obj = nbformat.from_dict(nb)
        nbformat.validate(nb_obj)
        print(" [PASS] nbformat schema validation passed.")
    except ImportError:
        # Fallback basic schema checks
        if "cells" in nb and "metadata" in nb and "nbformat" in nb:
            print(
                " [PASS] Basic notebook schema validated (nbformat library not installed)."
            )
        else:
            print(
                " [FAIL] Missing required top-level notebook keys (cells, metadata, nbformat)."
            )
            all_passed = False
    except Exception as e:
        print(f" [FAIL] nbformat schema error: {e}")
        all_passed = False

    # 3. Code cells syntax & AST
    transformer = None
    try:
        from IPython.core.inputtransformer2 import TransformerManager

        transformer = TransformerManager()
    except ImportError:
        pass

    orig_code_errors = set()
    if orig_path:
        try:
            with open(orig_path, encoding="utf-8") as f:
                _orig = json.load(f)
            for _idx, _cell in enumerate(_orig.get("cells", [])):
                if _cell.get("cell_type") == "code":
                    _lines = _cell.get("source", [])
                    _src = (
                        "".join(_lines) if isinstance(_lines, list) else _lines
                    )
                    if _check_cell_syntax(_src, transformer) is not None:
                        orig_code_errors.add(_idx)
        except Exception:
            pass

    code_cells_count = 0
    code_errors = []
    for idx, cell in enumerate(nb.get("cells", [])):
        if cell.get("cell_type") == "code":
            code_cells_count += 1
            src_lines = cell.get("source", [])
            src = (
                "".join(src_lines) if isinstance(src_lines, list) else src_lines
            )
            err = _check_cell_syntax(src, transformer)
            if err is not None:
                code_errors.append((idx, err))

    new_code_errors = [e for e in code_errors if e[0] not in orig_code_errors]
    inherited_errors = [e for e in code_errors if e[0] in orig_code_errors]

    if inherited_errors:
        print(
            f" [WARN] {len(inherited_errors)} code cell(s) have syntax errors inherited from original notebook:"
        )
        for idx, err in inherited_errors:
            print(f"        - Cell {idx}: {err}")

    if not new_code_errors:
        print(
            f" [PASS] All {code_cells_count} code cells passed AST syntax checks (no new errors)."
        )
    else:
        all_passed = False
        print(
            f" [FAIL] {len(new_code_errors)} code cell(s) failed syntax checks:"
        )
        for idx, err in new_code_errors:
            print(f"        - Cell {idx}: {err}")

    # 4. Markdown cells formatting
    md_cells_count = 0
    md_errors = []
    for idx, cell in enumerate(nb.get("cells", [])):
        if cell.get("cell_type") == "markdown":
            md_cells_count += 1
            src_lines = cell.get("source", [])
            src = (
                "".join(src_lines) if isinstance(src_lines, list) else src_lines
            )
            fences = [m for m in re.finditer(r"```", src)]
            if len(fences) % 2 != 0:
                md_errors.append(
                    (idx, f"Unclosed code fences ({len(fences)} backtick sets)")
                )

    if not md_errors:
        print(
            f" [PASS] All {md_cells_count} markdown cells passed formatting checks."
        )
    else:
        all_passed = False
        print(
            f" [FAIL] {len(md_errors)} markdown cell(s) have formatting issues:"
        )
        for idx, err in md_errors:
            print(f"        - Cell {idx}: {err}")

    # 5. Comparison with original notebook if provided
    if orig_path:
        print(f"\n--- Comparing with Original: {orig_path} ---")
        try:
            with open(orig_path, encoding="utf-8") as f:
                orig_nb = json.load(f)

            orig_cells = orig_nb.get("cells", [])
            target_cells = nb.get("cells", [])

            if len(orig_cells) != len(target_cells):
                print(
                    f" [FAIL] Cell count mismatch: {len(orig_cells)} original vs {len(target_cells)} target."
                )
                all_passed = False
            else:
                print(f" [PASS] Cell count matches: {len(orig_cells)} cells.")

            type_mismatches = []
            id_mismatches = []
            for i in range(min(len(orig_cells), len(target_cells))):
                if orig_cells[i].get("cell_type") != target_cells[i].get(
                    "cell_type"
                ):
                    type_mismatches.append(i)
                if orig_cells[i].get("id") != target_cells[i].get("id"):
                    id_mismatches.append(i)

            if not type_mismatches:
                print(" [PASS] Cell types match 1:1 across all cells.")
            else:
                print(
                    f" [FAIL] Cell type mismatch at indices: {type_mismatches}"
                )
                all_passed = False

            if not id_mismatches:
                print(" [PASS] Cell IDs match 1:1 across all cells.")
            else:
                print(
                    f" [WARN] Cell ID differences at indices: {id_mismatches}"
                )

            code_mismatches = []
            for i in range(min(len(orig_cells), len(target_cells))):
                if (
                    orig_cells[i].get("cell_type") == "code"
                    and target_cells[i].get("cell_type") == "code"
                ):
                    orig_lines = orig_cells[i].get("source", [])
                    orig_src = (
                        "".join(orig_lines)
                        if isinstance(orig_lines, list)
                        else orig_lines
                    )
                    target_lines = target_cells[i].get("source", [])
                    target_src = (
                        "".join(target_lines)
                        if isinstance(target_lines, list)
                        else target_lines
                    )
                    if _normalize_code_for_comparison(
                        orig_src, transformer
                    ) != _normalize_code_for_comparison(
                        target_src, transformer
                    ):
                        code_mismatches.append(i)

            if not code_mismatches:
                print(
                    " [PASS] Executable code & AST match 1:1 across all code cells (only comments/docstrings translated)."
                )
            else:
                print(
                    f" [FAIL] Executable code modification / hallucination detected at cell indices: {code_mismatches}"
                )
                all_passed = False

        except Exception as e:
            print(f" [FAIL] Could not load or compare original notebook: {e}")
            all_passed = False

    print("\n" + ("=" * 40))
    if all_passed:
        print("OVERALL RESULT: SUCCESS (Notebook is valid and intact)")
        return True
    else:
        print("OVERALL RESULT: FAILED (Issues detected)")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Validate a translated Jupyter Notebook."
    )
    parser.add_argument(
        "target", help="Path to the translated notebook (.ipynb)"
    )
    parser.add_argument(
        "--orig",
        help="Path to the original notebook to compare against",
        default=None,
    )
    args = parser.parse_args()

    success = validate_notebook(args.target, args.orig)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
