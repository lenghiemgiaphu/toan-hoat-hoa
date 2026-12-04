"""Sandbox (ADR-026), phần KIỂM TĨNH: AST allowlist (AST-01..AST-10) và bộ lọc token TeX (AST-09, Q7).

QUAN TRỌNG: allowlist AST KHÔNG phải ranh giới bảo mật; nó chỉ loại sớm và rẻ những mã sai hoặc nguy hiểm
để vòng Repair sửa. Ranh giới thật là tiến trình con có timeout, giới hạn RAM, thư mục tạm, môi trường đã
lọc khóa, TeX `openout_any=p` (`openin_any=a`: xem config.SANDBOX_TEX_OPENIN), trong container Docker (xem sandbox_run.py; phần chạy tiến trình con: chưa làm
ở phiên này). Thuần Python, không cần Manim.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import Any, Iterable, Optional

from pipeline import config as cfg

# --------------------------------------------------------------------------
# Hằng số của quy tắc
# --------------------------------------------------------------------------
ALLOWED_IMPORT_ROOTS = frozenset({"manim", "scene_lib", "numpy", "math"})   # S1: KHÔNG có sympy
STAR_IMPORT_ROOTS = frozenset({"manim", "scene_lib"})
ALLOWED_IMPORT_ALIASES = {"numpy": {"np", "numpy"}}     # import numpy as np

BANNED_NAMES = frozenset({
    "open", "eval", "exec", "compile", "__import__", "globals", "locals", "input",
    "vars", "dir", "breakpoint", "exit", "quit", "builtins", "__builtins__",
})
DYNAMIC_ATTR_FUNCS = frozenset({"getattr", "setattr", "delattr"})   # chỉ được gọi với tên là hằng chuỗi hợp lệ
SYSTEM_MODULE_NAMES = frozenset({
    "os", "sys", "subprocess", "socket", "shutil", "pathlib", "importlib", "ctypes",
    "pickle", "inspect", "tempfile", "urllib", "requests",
})
NUMPY_IO_NAMES = frozenset({
    "load", "save", "savez", "savez_compressed", "savetxt", "loadtxt", "genfromtxt", "fromfile",
    "tofile", "dump", "memmap", "ctypeslib", "f2py", "DataSource", "fromregex", "recfromcsv",
    "recfromtxt", "lib", "testing", "distutils",
})
MANIM_RISKY_NAMES = frozenset({
    "Code", "ImageMobject", "SVGMobject", "add_sound", "config", "tempconfig",
    "TexTemplate", "TexTemplateLibrary", "add_to_preamble", "add_to_document",
})
BANNED_KEYWORDS = frozenset({"tex_template", "tex_environment"})
BANNED_ATTR_NAMES = SYSTEM_MODULE_NAMES | NUMPY_IO_NAMES | MANIM_RISKY_NAMES
BANNED_REF_NAMES = SYSTEM_MODULE_NAMES | NUMPY_IO_NAMES | MANIM_RISKY_NAMES   # tên đứng một mình (qua import *)
FORBIDDEN_DURATION_NAMES = frozenset({"T", "target_duration"})

_FORBIDDEN_STMTS = {
    ast.Global: "global", ast.Nonlocal: "nonlocal", ast.With: "with", ast.Try: "try", ast.While: "while",
    ast.AsyncFunctionDef: "async def", ast.AsyncFor: "async for", ast.AsyncWith: "async with",
    ast.Await: "await", ast.Yield: "yield", ast.YieldFrom: "yield from",
}
if hasattr(ast, "TryStar"):
    _FORBIDDEN_STMTS[ast.TryStar] = "try*"

# AST-09 mở rộng: tên lệnh TeX chứa các chuỗi con này đều bị cấm (đọc/ghi tệp, nạp gói, thực thi gián tiếp)
_TEX_FORBIDDEN_SUBSTRINGS = (
    "input", "include", "open", "write", "read", "immediate", "catcode", "usepackage", "requirepackage",
    "documentclass", "csname", "scantokens", "special", "closein", "closeout", "detokenize", "pdffile",
)
_TEX_CTRL = re.compile(r"\\([A-Za-z@]+)")
_TEX_CARET = "^^"      # ^^5c = dấu gạch chéo ngược: cách che giấu \input


# --------------------------------------------------------------------------
# Kết quả
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Violation:
    rule: str          # AST-01 .. AST-10 | SYNTAX | TEX
    line: int
    message: str

    def __str__(self) -> str:
        return f"[{self.rule}] dòng {self.line}: {self.message}"


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    error_class: Optional[str]            # None | AST_VIOLATION | SYNTAX_ERROR (ESC-G2-1 Q4)
    violations: tuple[Violation, ...]

    def evidence(self, limit: int = 20) -> str:
        """Bằng chứng đưa cho REPAIR."""
        lines = [str(v) for v in self.violations[:limit]]
        if len(self.violations) > limit:
            lines.append(f"... và {len(self.violations) - limit} vi phạm nữa")
        return "\n".join(lines)


# --------------------------------------------------------------------------
# Bộ lọc token TeX (AST-09 + đường mẫu, Q7 điều kiện 3)
# --------------------------------------------------------------------------
def tex_violations(text: str) -> list[str]:
    """Danh sách token TeX bị cấm trong một chuỗi (rỗng nếu sạch)."""
    found: list[str] = []
    if _TEX_CARET in text:
        found.append("^^")
    for m in _TEX_CTRL.finditer(text):
        name = m.group(1).lower()
        if any(s in name for s in _TEX_FORBIDDEN_SUBSTRINGS):
            found.append("\\" + m.group(1))
    return found


def check_strings_for_tex(obj: Any, *, max_depth: int = 6, max_strings: int = 500, _count: Optional[list] = None,
                          _path: str = "") -> list[str]:
    """Duyệt mọi chuỗi (kể cả khóa dict) trong cấu trúc JSON-thuần (params, on_screen) và trả mô tả vi phạm.
    Đường mẫu dùng hàm này vì ở đó chuỗi là DỮ LIỆU lúc chạy, AST không nhìn thấy."""
    count = _count if _count is not None else [0]
    out: list[str] = []
    if max_depth < 0:
        return [f"{_path or '<gốc>'}: lồng quá sâu"]
    if isinstance(obj, str):
        count[0] += 1
        if count[0] > max_strings:
            return [f"{_path or '<gốc>'}: quá nhiều chuỗi (> {max_strings})"]
        for tok in tex_violations(obj):
            out.append(f"{_path or '<gốc>'}: token TeX bị cấm {tok!r}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            out += check_strings_for_tex(str(k), max_depth=max_depth - 1, max_strings=max_strings, _count=count,
                                         _path=f"{_path}<khóa {k!r}>")
            out += check_strings_for_tex(v, max_depth=max_depth - 1, max_strings=max_strings, _count=count,
                                         _path=f"{_path}.{k}" if _path else str(k))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            out += check_strings_for_tex(v, max_depth=max_depth - 1, max_strings=max_strings, _count=count,
                                         _path=f"{_path}[{i}]")
    return out


# --------------------------------------------------------------------------
# Kiểm tra AST
# --------------------------------------------------------------------------
def _root(module: str) -> str:
    return module.split(".", 1)[0]


def _const_str(node: ast.AST) -> Optional[str]:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _fold_strings(node: ast.AST) -> Optional[str]:
    """Gấp hằng chuỗi: 'a' + 'b' và f-string (phần biến thay bằng \\x00). None nếu không gấp được."""
    s = _const_str(node)
    if s is not None:
        return s
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        l, r = _fold_strings(node.left), _fold_strings(node.right)
        return None if l is None or r is None else l + r
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            parts.append(v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "\x00")
        return "".join(parts)
    return None


class _Checker(ast.NodeVisitor):
    def __init__(self, class_name: str) -> None:
        self.class_name = class_name
        self.v: list[Violation] = []
        self._handled_dyn: set[int] = set()
        self._reported_tex: set[tuple[int, str]] = set()

    def add(self, rule: str, node: ast.AST, msg: str) -> None:
        self.v.append(Violation(rule, getattr(node, "lineno", 0), msg))

    # ---- AST-06 / AST-07: cấu trúc module và lớp ----
    def check_module(self, tree: ast.Module) -> None:
        classes = []
        for i, n in enumerate(tree.body):
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                continue
            if (i == 0 and isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                    and isinstance(n.value.value, str)):
                continue                                     # docstring
            if isinstance(n, ast.ClassDef):
                classes.append(n)
                continue
            self.add("AST-06", n, f"ở cấp module chỉ được có import, docstring và đúng một class; gặp {type(n).__name__}")
        if len(classes) != 1:
            self.v.append(Violation("AST-06", classes[1].lineno if len(classes) > 1 else 1,
                                    f"cần đúng một class, có {len(classes)}"))
        for c in classes[:1]:
            self.check_class(c)

    def check_class(self, c: ast.ClassDef) -> None:
        if c.name != self.class_name:
            self.add("AST-07", c, f"tên class phải là {self.class_name}, nhận {c.name}")
        if c.decorator_list:
            self.add("AST-06", c, "class không được có decorator")
        if c.keywords:
            self.add("AST-06", c, "class không được có keyword (metaclass...)")
        if not (len(c.bases) == 1 and isinstance(c.bases[0], ast.Name) and c.bases[0].id == "VnScene"):
            self.add("AST-07", c, "class phải kế thừa đúng VnScene (một base, không keyword, không starargs)")
        construct = [n for n in c.body if isinstance(n, ast.FunctionDef) and n.name == "construct"]
        if not construct:
            self.add("AST-07", c, "thiếu phương thức construct(self)")
        for fn in construct:
            a = fn.args
            if [x.arg for x in a.args] != ["self"] or a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs:
                self.add("AST-07", fn, "construct phải có đúng một tham số: (self)")

    # ---- Duyệt chung ----
    def visit_Import(self, n: ast.Import) -> None:
        for a in n.names:
            root = _root(a.name)
            if root not in ALLOWED_IMPORT_ROOTS:
                self.add("AST-01", n, f"không được import {a.name!r} (chỉ {sorted(ALLOWED_IMPORT_ROOTS)})")
            elif a.name != root:
                self.add("AST-01", n, f"không được import mô-đun con {a.name!r}; chỉ import gói gốc")
            elif a.asname is not None and a.asname not in ALLOWED_IMPORT_ALIASES.get(root, ()):
                self.add("AST-01", n, f"bí danh {a.asname!r} không được phép cho {root}"
                                      + (" (chỉ np)" if root == "numpy" else " (không dùng bí danh)"))
        self.generic_visit(n)

    def visit_ImportFrom(self, n: ast.ImportFrom) -> None:
        mod = n.module or ""
        if n.level:
            self.add("AST-01", n, "cấm import tương đối")
        elif _root(mod) not in ALLOWED_IMPORT_ROOTS:
            self.add("AST-01", n, f"không được import từ {mod!r} (chỉ {sorted(ALLOWED_IMPORT_ROOTS)})")
        elif mod != _root(mod):
            self.add("AST-01", n, f"không được import từ mô-đun con {mod!r}; chỉ import từ gói gốc")
        for a in n.names:
            if a.name == "*":
                if mod not in STAR_IMPORT_ROOTS:
                    self.add("AST-01", n, f"import * chỉ cho phép từ {sorted(STAR_IMPORT_ROOTS)}")
                continue
            if "__" in a.name or (a.asname and "__" in a.asname):
                self.add("AST-03", n, f"không được import tên có __: {a.name!r}")
            bad = a.name in BANNED_REF_NAMES or (a.asname in BANNED_REF_NAMES if a.asname else False)
            if bad:
                self.add("AST-04" if a.name in NUMPY_IO_NAMES else "AST-05" if a.name in MANIM_RISKY_NAMES else "AST-03",
                         n, f"không được import tên bị cấm {a.name!r}")
        self.generic_visit(n)

    def visit_Name(self, n: ast.Name) -> None:
        i = n.id
        if "__" in i:
            self.add("AST-03", n, f"tên có __ bị cấm: {i!r}")
        elif i in BANNED_NAMES:
            self.add("AST-02", n, f"tên bị cấm: {i!r}")
        elif i in DYNAMIC_ATTR_FUNCS and id(n) not in self._handled_dyn:
            self.add("AST-02", n, f"{i} chỉ được gọi trực tiếp với tên thuộc tính là hằng chuỗi hợp lệ")
        elif i in SYSTEM_MODULE_NAMES:
            self.add("AST-03", n, f"tên mô-đun hệ thống bị cấm: {i!r}")
        elif i in NUMPY_IO_NAMES:
            self.add("AST-04", n, f"tên I/O tệp bị cấm: {i!r}")
        elif i in MANIM_RISKY_NAMES:
            self.add("AST-05", n, f"tên Manim bị cấm (đọc tệp hoặc đổi cấu hình): {i!r}")
        if isinstance(n.ctx, ast.Store) and i in FORBIDDEN_DURATION_NAMES:
            self.add("AST-07", n, f"không được tự đặt {i}: thời lượng truyền qua cls(duration=T)")

    def visit_Attribute(self, n: ast.Attribute) -> None:
        a = n.attr
        if "__" in a:
            self.add("AST-03", n, f"thuộc tính có __ bị cấm: .{a}")
        elif a in SYSTEM_MODULE_NAMES:
            self.add("AST-03", n, f"thuộc tính hệ thống bị cấm: .{a}")
        elif a in NUMPY_IO_NAMES:
            self.add("AST-04", n, f"thuộc tính I/O tệp bị cấm: .{a}")
        elif a in MANIM_RISKY_NAMES:
            self.add("AST-05", n, f"thuộc tính Manim bị cấm: .{a}")
        if isinstance(n.ctx, (ast.Store, ast.Del)) and a in FORBIDDEN_DURATION_NAMES:
            self.add("AST-07", n, f"không được gán/xoá .{a}")
        self.generic_visit(n)

    def visit_FunctionDef(self, n: ast.FunctionDef) -> None:
        if "__" in n.name:
            self.add("AST-03", n, f"tên hàm có __ bị cấm: {n.name!r} (dùng construct, không dùng __init__)")
        if n.decorator_list:
            self.add("AST-06", n, "hàm không được có decorator")
        self.generic_visit(n)

    def visit_ClassDef(self, n: ast.ClassDef) -> None:
        # class cấp module đã đi qua check_class; mọi class khác (lồng nhau) bị cấm. Luôn duyệt thân class.
        if not getattr(n, "_checked_top", False):
            self.add("AST-06", n, "không được định nghĩa class lồng nhau")
        self.generic_visit(n)

    def visit_keyword(self, n: ast.keyword) -> None:
        if n.arg in BANNED_KEYWORDS:
            self.add("AST-09", n.value, f"keyword {n.arg!r} bị cấm (nạp TeX tùy ý)")
        if n.arg and "__" in n.arg:
            self.add("AST-03", n.value, f"keyword có __ bị cấm: {n.arg!r}")
        self.generic_visit(n)

    def visit_Call(self, n: ast.Call) -> None:
        f = n.func
        if isinstance(f, ast.Name) and f.id in DYNAMIC_ATTR_FUNCS:
            ok = False
            if len(n.args) >= 2:
                s = _const_str(n.args[1])
                if s is not None and s.isidentifier() and "__" not in s:
                    if s in BANNED_ATTR_NAMES or s in FORBIDDEN_DURATION_NAMES:
                        self.add("AST-02", n, f"{f.id} với tên thuộc tính bị cấm {s!r}")
                    ok = True
            if ok:
                self._handled_dyn.add(id(f))
            else:
                self.add("AST-02", n, f"{f.id} chỉ cho phép khi tên thuộc tính là hằng chuỗi hợp lệ (không động)")
        self.generic_visit(n)

    def visit_Constant(self, n: ast.Constant) -> None:
        if isinstance(n.value, str):
            s = n.value
            if "__" in s:
                self.add("AST-03", n, "chuỗi chứa __ bị cấm (chặn lách qua getattr/format)")
            self._check_tex(n, s)

    def visit_JoinedStr(self, n: ast.JoinedStr) -> None:
        folded = _fold_strings(n)
        if folded is not None:
            self._check_tex(n, folded)
        self.generic_visit(n)

    def visit_BinOp(self, n: ast.BinOp) -> None:
        if isinstance(n.op, ast.Add):
            folded = _fold_strings(n)
            if folded is not None:
                self._check_tex(n, folded)   # 'in' + 'put' ghép thành lệnh bị cấm
        self.generic_visit(n)

    def _check_tex(self, n: ast.AST, text: str) -> None:
        for tok in tex_violations(text):
            key = (getattr(n, "lineno", 0), tok)
            if key in self._reported_tex:
                continue
            self._reported_tex.add(key)
            self.add("AST-09", n, f"token TeX bị cấm {tok!r} trong chuỗi")

    def generic_visit(self, node: ast.AST) -> None:
        t = type(node)
        if t in _FORBIDDEN_STMTS:
            self.add("AST-08", node, f"cấu trúc bị cấm: {_FORBIDDEN_STMTS[t]}")
        super().generic_visit(node)


def check_code(code: str, class_name: str) -> CheckResult:
    """Kiểm tĩnh mã cảnh do LLM sinh. class_name là tên lớp bắt buộc (Scene_N, Q1)."""
    viol: list[Violation] = []
    nbytes = len(code.encode("utf-8"))
    nlines = len(code.splitlines())
    if nbytes > cfg.SANDBOX_MAX_CODE_BYTES:
        viol.append(Violation("AST-10", 1, f"mã dài {nbytes} byte, tối đa {cfg.SANDBOX_MAX_CODE_BYTES}"))
    if nlines > cfg.SANDBOX_MAX_CODE_LINES:
        viol.append(Violation("AST-10", 1, f"mã dài {nlines} dòng, tối đa {cfg.SANDBOX_MAX_CODE_LINES}"))
    if viol:
        return CheckResult(False, "AST_VIOLATION", tuple(viol))      # không parse mã quá lớn
    if "\x00" in code:
        return CheckResult(False, "SYNTAX_ERROR", (Violation("SYNTAX", 1, "mã chứa ký tự NUL"),))
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return CheckResult(False, "SYNTAX_ERROR", (Violation("SYNTAX", e.lineno or 0, f"lỗi cú pháp: {e.msg}"),))
    except (ValueError, RecursionError, MemoryError) as e:
        return CheckResult(False, "SYNTAX_ERROR", (Violation("SYNTAX", 0, f"không phân tích được: {type(e).__name__}"),))
    ck = _Checker(class_name)
    ck.check_module(tree)
    # class cấp module đã đi qua check_class: đánh dấu để visit_ClassDef không báo là "lồng nhau"
    for n in tree.body:
        if isinstance(n, ast.ClassDef):
            n._checked_top = True          # type: ignore[attr-defined]
    ck.visit(tree)
    ck.v.sort(key=lambda x: (x.line, x.rule))
    # bỏ trùng hoàn toàn
    seen, uniq = set(), []
    for x in ck.v:
        if (x.rule, x.line, x.message) not in seen:
            seen.add((x.rule, x.line, x.message))
            uniq.append(x)
    if uniq:
        return CheckResult(False, "AST_VIOLATION", tuple(uniq))
    return CheckResult(True, None, ())
