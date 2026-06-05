#!/usr/bin/env python3
"""
分析 rag4mac 各 Python 模块的函数调用关系，生成文件头「流程图式调用链文档」。

用法:
    python scripts/gen_module_docs.py          # 预览到 stdout
    python scripts/gen_module_docs.py --write  # 写回各 .py 文件开头
"""

from __future__ import annotations

import argparse
import ast
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "rag4mac"

SKIP_FILES = {
    "__init__.py",
    "config.py",
    "core.py",
    "app.py",
    "query.py",
    "chat.py",
    "pipeline.py",
    "store.py",
}
BOX_INNER = 22  # 方框内文本最大宽度


def module_name(path: Path) -> str:
    rel = path.relative_to(ROOT)
    parts = list(rel.with_suffix("").parts)
    return ".".join(parts)


def first_line(doc: str | None) -> str:
    if not doc:
        return "（无说明）"
    for line in doc.strip().splitlines():
        line = line.strip()
        if line:
            return line
    return "（无说明）"


def parse_returns_desc(doc: str | None) -> str:
    if not doc:
        return ""
    m = re.search(r"Returns:\s*\n\s+(.+)", doc)
    if m:
        return m.group(1).strip().split("\n")[0][:50]
    return ""


def fmt_annotation(node: ast.AST | None) -> str:
    if node is None:
        return ""
    try:
        return ast.unparse(node).replace(" | ", "|")
    except Exception:
        return ""


def truncate(text: str, width: int) -> str:
    text = text.replace("\n", " ").strip()
    if len(text) <= width:
        return text
    return text[: width - 1] + "…"


class FuncInfo:
    def __init__(
        self,
        name: str,
        path: Path,
        summary: str,
        params: list[str],
        ret_type: str,
        ret_desc: str,
        is_async: bool,
    ):
        self.name = name
        self.path = path
        self.summary = summary
        self.params = params
        self.ret_type = ret_type
        self.ret_desc = ret_desc
        self.is_async = is_async

    @property
    def inputs_label(self) -> str:
        if not self.params:
            return "（无参）"
        return ", ".join(self.params)

    @property
    def outputs_label(self) -> str:
        if self.ret_desc:
            return truncate(self.ret_desc, 40)
        if self.ret_type:
            return self.ret_type
        return "None"


class ModuleAnalyzer(ast.NodeVisitor):
    def __init__(self, path: Path):
        self.path = path
        self.funcs: dict[str, FuncInfo] = {}
        self.callees: dict[str, set[str]] = defaultdict(set)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._register(node, node.name, False)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._register(node, node.name, True)

    def _register(self, node: ast.AST, name: str, is_async: bool) -> None:
        doc = ast.get_docstring(node)
        params: list[str] = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args.args
            d_off = len(args) - len(node.args.defaults)
            for i, arg in enumerate(args):
                if arg.arg in ("self", "cls"):
                    continue
                opt = i >= d_off and node.args.defaults
                params.append(f"{arg.arg}?" if opt else arg.arg)
            if node.args.vararg:
                params.append(f"*{node.args.vararg.arg}")
            ret = fmt_annotation(node.returns) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else ""
        else:
            ret = ""

        self.funcs[name] = FuncInfo(
            name, self.path, first_line(doc), params, ret, parse_returns_desc(doc), is_async
        )
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                callee = self._call_name(child.func)
                if callee:
                    self.callees[name].add(callee)
        self.generic_visit(node)

    def _call_name(self, node: ast.AST) -> str | None:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return None


def collect_external_calls(path: Path, all_funcs: dict[str, FuncInfo]) -> set[str]:
    text = path.read_text(encoding="utf-8")
    mod = module_name(path)
    short = path.stem
    called: set[str] = set()
    for other in PKG.rglob("*.py"):
        if other == path:
            continue
        try:
            ot = other.read_text(encoding="utf-8")
        except OSError:
            continue
        for name in all_funcs:
            patterns = [
                rf"\b{re.escape(short)}\.{re.escape(name)}\s*\(",
                rf"from\s+{re.escape(mod)}\s+import\s+[^#\n]*\b{re.escape(name)}\b",
            ]
            if any(re.search(p, ot) for p in patterns):
                called.add(name)
    return called


def build_intra_callers(callees: dict[str, set[str]], funcs: dict[str, FuncInfo]) -> dict[str, set[str]]:
    callers: dict[str, set[str]] = defaultdict(set)
    for caller, names in callees.items():
        for name in names:
            if name in funcs:
                callers[name].add(caller)
    return callers


def _box_row(text: str, width: int) -> str:
    return f"│ {text:<{width}} │"


def render_method_box(info: FuncInfo, prefix: str = "") -> list[str]:
    """单个方法的 入 → 方框 → 出。"""
    w = BOX_INNER
    name_line = truncate(f"{info.name}()", w)
    summary_line = truncate(info.summary, w)
    top = f"{prefix}┌{'─' * (w + 2)}┐"
    bot = f"{prefix}└{'─' * (w + 2)}┘"
    lines = [
        f"{prefix}      ╭─ 入 ─ {truncate(info.inputs_label, w - 6)}",
        f"{prefix}      │",
        f"{prefix}      ▼",
        top,
        _box_row(name_line, w),
        _box_row(summary_line, w),
        bot,
        f"{prefix}      │",
        f"{prefix}      ▼",
        f"{prefix}      ╰─ 出 ─ {truncate(info.outputs_label, w - 6)}",
    ]
    return lines


def render_flow(
    root: str,
    callees: dict[str, set[str]],
    funcs: dict[str, FuncInfo],
    prefix: str,
    seen: set[str],
) -> list[str]:
    """从 root 向下渲染流程图（含子方法并列）。"""
    if root not in funcs:
        return []
    if root in seen:
        return [f"{prefix}  ↳ {root}() （已在上方出现，略）"]
    seen = seen | {root}
    info = funcs[root]
    lines = render_method_box(info, prefix)
    children = sorted(callees.get(root, set()) & funcs.keys())
    if not children:
        return lines

    lines.append(f"{prefix}      │")
    if len(children) == 1:
        lines.append(f"{prefix}      ▼")
        lines.extend(render_flow(children[0], callees, funcs, prefix, seen))
        return lines

    lines.append(f"{prefix}      │  子方法调用：")
    for child in children:
        lines.append(f"{prefix}      ├─► {child}()")
        lines.extend(render_flow(child, callees, funcs, prefix + "      │   ", seen))
    return lines


def render_standalone_box(info: FuncInfo) -> list[str]:
    lines = [f"  ┌─ 独立方法 ─────────────────"]
    lines.extend(render_method_box(info, "  "))
    return lines


def generate_overview(path: Path, external_api: set[str]) -> str:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    analyzer = ModuleAnalyzer(path)
    analyzer.visit(tree)
    funcs = analyzer.funcs
    callees = analyzer.callees
    callers = build_intra_callers(callees, funcs)

    if not funcs:
        return ""

    entry_points = []
    for name in sorted(funcs):
        if name == "main" or name in external_api or not callers.get(name):
            entry_points.append(name)

    covered: set[str] = set()

    lines = [
        '"""',
        f"模块：{module_name(path)}",
        f"路径：{path.relative_to(ROOT)}",
        "",
        "【本文件做什么】",
        first_line(ast.get_docstring(tree)) if ast.get_docstring(tree) else "（见下方流程图）",
        "",
        "【方法流程图】仅方法级：入 → 方框(方法) → 出，不展开方法内 if/for 细节",
        "  图例: ╭─入─╮ 箭头向下进入方框，方框下 ╰─出─╯ 为返回值，├─► 为调用的子方法",
        "",
    ]

    public_entries = [
        ep for ep in entry_points
        if not ep.startswith("_") or ep in external_api or ep == "main"
    ]

    for ep in public_entries:
        lines.append("─" * 48)
        tag = " [对外 API]" if ep in external_api or ep == "main" else ""
        lines.append(f"流程入口: {ep}(){tag}")
        lines.append("")
        lines.extend(render_flow(ep, callees, funcs, "", set()))
        lines.append("")
        covered.add(ep)
        stack = [ep]
        while stack:
            n = stack.pop()
            covered.add(n)
            for c in callees.get(n, set()):
                if c in funcs:
                    covered.add(c)
                    stack.append(c)

    standalone = [n for n in sorted(funcs) if n not in covered]
    if standalone:
        lines.append("─" * 48)
        lines.append("【独立方法】未落在上述流程树中")
        lines.append("")
        for name in standalone:
            info = funcs[name]
            tag = "对外 API" if name in external_api else "内部"
            lines.append(f"  · {name}() [{tag}]")
            lines.extend(render_standalone_box(info))
            lines.append("")

    lines.append("（由 scripts/gen_module_docs.py 生成；改签名/调用后请重新运行 --write）")
    lines.append('"""')
    return "\n".join(lines)


def replace_module_docstring(path: Path, new_doc: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.startswith('"""') or text.startswith("'''"):
        quote = '"""' if text.startswith('"""') else "'''"
        end = text.find(quote, 3)
        if end == -1:
            raise ValueError(f"unclosed docstring: {path}")
        rest = text[end + 3 :]
        if rest.startswith("\n"):
            rest = rest[1:]
        path.write_text(new_doc + "\n\n" + rest, encoding="utf-8")
    else:
        path.write_text(new_doc + "\n\n" + text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="写回源文件开头")
    args = parser.parse_args()

    targets = sorted(
        p for p in PKG.rglob("*.py")
        if p.name not in SKIP_FILES and p.stat().st_size > 0
    )

    all_external: dict[Path, set[str]] = {}
    for path in targets:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        a = ModuleAnalyzer(path)
        a.visit(tree)
        all_external[path] = collect_external_calls(path, a.funcs)

    for path in targets:
        doc = generate_overview(path, all_external[path])
        if not doc:
            continue
        print("=" * 60)
        print(doc)
        if args.write:
            replace_module_docstring(path, doc)
            print(f"[written] {path.relative_to(ROOT)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
