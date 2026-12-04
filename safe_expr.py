"""Bộ đánh giá biểu thức an toàn (ADR-029). Thuần Python, không cần Manim.

Chuỗi hàm số do LLM điền (tham số `expr` của mẫu cảnh) KHÔNG BAO GIỜ được thực thi bằng eval, exec, compile,
sympify hay parse_expr. Quy trình:
  1. Giới hạn độ dài chuỗi, rồi duyệt từng ký tự theo danh sách cho phép (ASCII), TRƯỚC khi gọi parser.
  2. Tự tách token: kiểm số chữ số của hằng, tên cho phép, độ sâu ngoặc, số token, nhân ngầm ("2x"), "**".
  3. ast.parse(mode="eval") chỉ để phân tích cú pháp. Cây AST sau đó được kiểm lại từng nút bằng danh sách cho phép.
  4. Giá trị (SafeExpr.__call__) và công thức hiển thị (SafeExpr.tex) cùng được sinh bằng cách DUYỆT CÙNG MỘT cây AST,
     nên công thức hiện trên màn hình luôn trùng hàm được vẽ.

Cho phép: số (tối đa 7 chữ số nguyên, 6 chữ số thập phân), biến x, + - * / ^ (lũy thừa), ngoặc,
hàm sin cos tan sqrt exp ln abs (mỗi hàm đúng một đối số), hằng pi và e. Phép nhân PHẢI viết dấu *.
Không có: nhân ngầm, **, //, %, dấu phẩy, thuộc tính, chỉ số, chuỗi, lambda, comprehension, tên khác.
"""
from __future__ import annotations

import ast
import math
import re
import warnings
from typing import Callable, Iterable, Optional

from pipeline import config as cfg


class ExprError(ValueError):
    """Biểu thức không hợp lệ hoặc không tính được. Thông điệp bằng tiếng Việt, không chứa stack trace."""


VARIABLE = "x"
CONSTANTS = {"pi": math.pi, "e": math.e}
_CONST_TEX = {"pi": r"\pi", "e": "e"}
FUNCTION_NAMES = ("sin", "cos", "tan", "sqrt", "exp", "ln", "abs")
_ALLOWED_NAMES_TEXT = "x, pi, e, sin, cos, tan, sqrt, exp, ln, abs"

_ALLOWED_CHARS = frozenset("0123456789.+-*/^() abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
_NUM_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?|\.[0-9]+")
_NAME_RE = re.compile(r"[A-Za-z]+")
_BIN_OPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)
_UNARY_OPS = (ast.UAdd, ast.USub)


# --------------------------------------------------------------------------
# Bước 1-2: kiểm chuỗi và tách token (trước khi phân tích cú pháp)
# --------------------------------------------------------------------------
def _check_string(source: object) -> str:
    if not isinstance(source, str):
        raise ExprError("biểu thức phải là một chuỗi")
    if len(source) > cfg.EXPR_MAX_CHARS:
        raise ExprError(f"biểu thức quá dài ({len(source)} ký tự, tối đa {cfg.EXPR_MAX_CHARS})")
    for ch in source:
        if ch not in _ALLOWED_CHARS:
            raise ExprError(f"ký tự không được phép {ch!r} (U+{ord(ch):04X}); "
                            "chỉ dùng chữ số, dấu chấm thập phân, + - * / ^, ngoặc tròn và chữ Latin")
    if not source.strip():
        raise ExprError("biểu thức rỗng")
    return source


def _tokenize(src: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    i, n, depth = 0, len(src), 0
    while i < n:
        c = src[i]
        if c == " ":
            i += 1
            continue
        if c in "+-*/^":
            tokens.append(("op", c))
            i += 1
        elif c == "(":
            depth += 1
            if depth > cfg.EXPR_MAX_PAREN_DEPTH:
                raise ExprError(f"ngoặc lồng quá sâu (tối đa {cfg.EXPR_MAX_PAREN_DEPTH} cấp)")
            tokens.append(("lp", c))
            i += 1
        elif c == ")":
            depth -= 1
            if depth < 0:
                raise ExprError("thừa dấu ngoặc đóng ')'")
            tokens.append(("rp", c))
            i += 1
        elif c.isalpha():
            m = _NAME_RE.match(src, i)
            assert m is not None  # c là chữ Latin ASCII (đã qua danh sách ký tự)
            tokens.append(("name", m.group(0)))
            i = m.end()
        else:  # chữ số hoặc dấu chấm
            m = _NUM_RE.match(src, i)
            if m is None:
                raise ExprError("dấu '.' đặt sai chỗ (số thập phân viết dạng 0.5, dùng dấu chấm)")
            text = m.group(0)
            int_part, _, dec_part = text.partition(".")
            if len(int_part) > cfg.EXPR_MAX_INT_DIGITS:
                raise ExprError(f"số quá lớn: {text[:20]!r} (tối đa {cfg.EXPR_MAX_INT_DIGITS} chữ số nguyên)")
            if len(dec_part) > cfg.EXPR_MAX_DECIMALS:
                raise ExprError(f"số có quá nhiều chữ số thập phân: {text[:20]!r} (tối đa {cfg.EXPR_MAX_DECIMALS})")
            if len(int_part) > 1 and int_part[0] == "0":
                raise ExprError(f"số không được có chữ số 0 thừa ở đầu: {text!r}")
            tokens.append(("num", text))
            i = m.end()
        if len(tokens) > cfg.EXPR_MAX_TOKENS:
            raise ExprError(f"biểu thức quá phức tạp (quá {cfg.EXPR_MAX_TOKENS} thành phần)")
    if depth != 0:
        raise ExprError("thiếu dấu ngoặc đóng ')'")
    if not tokens:
        raise ExprError("biểu thức rỗng")
    return tokens


def _check_tokens(tokens: list[tuple[str, str]]) -> None:
    prev: Optional[tuple[str, str]] = None
    for kind, text in tokens:
        if kind == "name" and text not in CONSTANTS and text != VARIABLE and text not in FUNCTION_NAMES:
            hint = " (logarit tự nhiên viết ln)" if text in ("log", "lg") else ""
            raise ExprError(f"tên không được phép: {text!r}; chỉ dùng {_ALLOWED_NAMES_TEXT}{hint}")
        if prev is not None:
            pk, pt = prev
            prev_is_func = pk == "name" and pt in FUNCTION_NAMES
            if prev_is_func and kind != "lp":
                raise ExprError(f"hàm {pt} phải viết dạng {pt}(...)")
            prev_value_end = pk in ("num", "rp") or (pk == "name" and not prev_is_func)
            value_start = kind in ("num", "name", "lp")
            if prev_value_end and value_start:
                raise ExprError(f"thiếu dấu * (nhân) giữa {pt!r} và {text!r}; phép nhân phải viết rõ, ví dụ 2*x")
            if pk == "op" and pt == "*" and kind == "op" and text == "*":
                raise ExprError("không dùng ** cho lũy thừa; hãy viết ^")
        prev = (kind, text)
    if prev is not None and prev[0] == "name" and prev[1] in FUNCTION_NAMES:
        raise ExprError(f"hàm {prev[1]} phải viết dạng {prev[1]}(...)")


# --------------------------------------------------------------------------
# Bước 3: kiểm cây AST bằng danh sách cho phép
# --------------------------------------------------------------------------
def _uses_x(node: ast.AST) -> bool:
    t = type(node)
    if t is ast.Name:
        return node.id == VARIABLE
    if t is ast.UnaryOp:
        return _uses_x(node.operand)
    if t is ast.BinOp:
        return _uses_x(node.left) or _uses_x(node.right)
    if t is ast.Call:
        return any(_uses_x(a) for a in node.args)
    return False


def _validate(node: ast.AST, depth: int) -> None:
    if depth > cfg.EXPR_MAX_AST_DEPTH:
        raise ExprError(f"biểu thức lồng quá sâu (tối đa {cfg.EXPR_MAX_AST_DEPTH} tầng)")
    t = type(node)
    if t is ast.Constant:
        v = node.value
        if type(v) not in (int, float):          # loại bool, None, chuỗi, bytes, complex, Ellipsis
            raise ExprError("chỉ cho phép hằng số thực")
        if not math.isfinite(float(v)) or abs(float(v)) >= 10 ** cfg.EXPR_MAX_INT_DIGITS:
            raise ExprError("hằng số quá lớn")
    elif t is ast.Name:
        if node.id != VARIABLE and node.id not in CONSTANTS:
            raise ExprError(f"tên không được phép: {node.id!r}")
    elif t is ast.UnaryOp:
        if type(node.op) not in _UNARY_OPS:
            raise ExprError("toán tử một ngôi không được phép")
        _validate(node.operand, depth + 1)
    elif t is ast.BinOp:
        if type(node.op) not in _BIN_OPS:
            raise ExprError("toán tử không được phép (chỉ + - * / ^)")
        _validate(node.left, depth + 1)
        _validate(node.right, depth + 1)
        if type(node.op) is ast.Pow and not _uses_x(node.right):
            exponent = _eval(node.right, 0.0)     # số mũ hằng: kiểm ngay khi biên dịch
            if abs(exponent) > cfg.EXPR_MAX_EXPONENT:
                raise ExprError(f"số mũ {exponent:g} vượt giới hạn ±{cfg.EXPR_MAX_EXPONENT:g}")
    elif t is ast.Call:
        ok = (type(node.func) is ast.Name and node.func.id in FUNCTION_NAMES
              and len(node.args) == 1 and not node.keywords)
        if not ok:
            raise ExprError("chỉ gọi hàm dạng sin(...), cos(...), tan(...), sqrt(...), exp(...), ln(...), abs(...)")
        _validate(node.args[0], depth + 1)
    else:
        raise ExprError(f"cấu trúc không được phép trong biểu thức: {t.__name__}")


# --------------------------------------------------------------------------
# Tính giá trị: duyệt cây, KHÔNG dùng eval. Mọi phép tính bằng số thực (float)
# --------------------------------------------------------------------------
def _finite(v: float) -> float:
    if not math.isfinite(v):
        raise ExprError("kết quả tràn số hoặc không xác định")
    return v


def _pow(a: float, b: float) -> float:
    if abs(b) > cfg.EXPR_MAX_EXPONENT:
        raise ExprError(f"số mũ {b:g} vượt giới hạn ±{cfg.EXPR_MAX_EXPONENT:g}")
    try:
        return math.pow(a, b)
    except ValueError:
        raise ExprError("lũy thừa không xác định (cơ số âm với số mũ không nguyên, hoặc 0 mũ âm)") from None
    except OverflowError:
        raise ExprError("lũy thừa tràn số") from None


def _call(name: str, v: float) -> float:
    try:
        if name == "sin":
            return math.sin(v)
        if name == "cos":
            return math.cos(v)
        if name == "tan":
            return math.tan(v)
        if name == "sqrt":
            if v < 0:
                raise ExprError("căn bậc hai của số âm")
            return math.sqrt(v)
        if name == "exp":
            return math.exp(v)
        if name == "ln":
            if v <= 0:
                raise ExprError("ln của số không dương")
            return math.log(v)
        if name == "abs":
            return abs(v)
    except ExprError:
        raise                                   # ExprError kế thừa ValueError: giữ nguyên thông điệp riêng ở trên
    except OverflowError:
        raise ExprError(f"{name} tràn số") from None
    except ValueError:
        raise ExprError(f"{name} không xác định tại giá trị này") from None
    raise ExprError(f"hàm không được phép: {name!r}")


def _eval(node: ast.AST, x: float) -> float:
    t = type(node)
    if t is ast.Constant:
        return float(node.value)
    if t is ast.Name:
        return x if node.id == VARIABLE else CONSTANTS[node.id]
    if t is ast.UnaryOp:
        v = _eval(node.operand, x)
        return -v if type(node.op) is ast.USub else v
    if t is ast.BinOp:
        a = _eval(node.left, x)
        b = _eval(node.right, x)
        op = type(node.op)
        if op is ast.Add:
            r = a + b
        elif op is ast.Sub:
            r = a - b
        elif op is ast.Mult:
            r = a * b
        elif op is ast.Div:
            if b == 0.0:
                raise ExprError("chia cho 0")
            r = a / b
        elif op is ast.Pow:
            r = _pow(a, b)
        else:
            raise ExprError("toán tử không được phép")
        return _finite(r)
    if t is ast.Call:
        return _finite(_call(node.func.id, _eval(node.args[0], x)))
    raise ExprError("cấu trúc không được phép")


# --------------------------------------------------------------------------
# Sinh công thức TeX từ CÙNG cây AST
# --------------------------------------------------------------------------
_ADD, _MUL, _NEG, _POW, _ATOM = 1, 2, 3, 4, 5


def _unwrap(node: ast.AST) -> ast.AST:
    while type(node) is ast.UnaryOp and type(node.op) is ast.UAdd:   # "+u" hiển thị như "u"
        node = node.operand
    return node


def _prec(node: ast.AST) -> int:
    node = _unwrap(node)
    t = type(node)
    if t is ast.BinOp:
        op = type(node.op)
        if op in (ast.Add, ast.Sub):
            return _ADD
        if op in (ast.Mult, ast.Div):
            return _MUL
        return _POW
    if t is ast.UnaryOp:
        return _NEG
    return _ATOM


def _num_tex(v: float) -> str:
    s = f"{float(v):.{cfg.EXPR_MAX_DECIMALS}f}".rstrip("0").rstrip(".")
    return (s or "0").replace(".", "{,}")


def number_tex(v: float) -> str:
    """Số thực viết cho TeX, dùng dấu phẩy thập phân kiểu Việt: 0{,}25 (tối đa 6 chữ số thập phân)."""
    return _num_tex(v)


def _paren(s: str) -> str:
    return r"\left(" + s + r"\right)"


def _tex(node: ast.AST) -> str:
    node = _unwrap(node)
    t = type(node)
    if t is ast.Constant:
        return _num_tex(node.value)
    if t is ast.Name:
        return "x" if node.id == VARIABLE else _CONST_TEX[node.id]
    if t is ast.UnaryOp:
        inner = _tex(node.operand)
        if _prec(node.operand) <= _ADD or type(_unwrap(node.operand)) is ast.UnaryOp:
            inner = _paren(inner)
        return "-" + inner
    if t is ast.Call:
        arg = _tex(node.args[0])
        name = node.func.id
        if name == "sqrt":
            return r"\sqrt{" + arg + "}"
        if name == "exp":
            return "e^{" + arg + "}"
        if name == "abs":
            return r"\left|" + arg + r"\right|"
        return "\\" + name + _paren(arg)               # sin, cos, tan, ln
    op = type(node.op)
    left, right = node.left, node.right
    if op is ast.Div:
        return r"\frac{" + _tex(left) + "}{" + _tex(right) + "}"
    if op is ast.Pow:
        base = _tex(left)
        bu = _unwrap(left)
        simple = type(bu) in (ast.Constant, ast.Name) or (
            type(bu) is ast.Call and bu.func.id in ("sqrt", "abs"))
        if not simple:
            base = _paren(base)
        return base + "^{" + _tex(right) + "}"
    ls, rs = _tex(left), _tex(right)
    ru = _unwrap(right)
    if op in (ast.Add, ast.Sub):
        right_needs = type(ru) is ast.UnaryOp or (op is ast.Sub and _prec(right) == _ADD)
        if right_needs:
            rs = _paren(rs)
        return ls + ("+" if op is ast.Add else "-") + rs
    # nhân
    if _prec(left) < _MUL:
        ls = _paren(ls)
    if _prec(right) < _MUL or type(ru) is ast.UnaryOp:
        rs = _paren(rs)
    if type(_unwrap(left)) is ast.Constant and rs[0] not in "0123456789-{" and not rs.startswith(r"\frac"):
        return ls + rs                                  # 2x, 3\sin(x): viết liền cho tự nhiên
    return ls + r"\cdot " + rs


# --------------------------------------------------------------------------
# Giao diện công khai
# --------------------------------------------------------------------------
class SafeExpr:
    """Biểu thức đã kiểm. Gọi như hàm một biến: fn(x) -> float. fn.tex() -> TeX sinh từ cùng cây AST."""

    __slots__ = ("source", "_root")

    def __init__(self, source: str, root: ast.AST) -> None:
        self.source = source
        self._root = root

    def __call__(self, x) -> float:
        try:
            xv = float(x)
        except (TypeError, ValueError):
            raise ExprError("x phải là một số") from None
        if not math.isfinite(xv):
            raise ExprError("x phải hữu hạn")
        return _eval(self._root, xv)

    def tex(self, prefix: str = "") -> str:
        """Công thức TeX (toán thuần). prefix thường là "y=" ."""
        return prefix + _tex(self._root)

    def as_function(self) -> Callable[[float], float]:
        """Hàm Python thường (đóng gói), dùng để đưa cho Manim vẽ."""
        def f(x):
            return self(x)
        return f

    @property
    def uses_variable(self) -> bool:
        return _uses_x(self._root)

    def __repr__(self) -> str:
        return f"SafeExpr({self.source!r})"


def compile_expr(source: str) -> SafeExpr:
    """Kiểm và biên dịch chuỗi biểu thức. Ném ExprError (thông điệp tiếng Việt) nếu không hợp lệ."""
    src = _check_string(source)
    tokens = _tokenize(src)
    _check_tokens(tokens)
    py_src = src.strip().replace("^", "**")          # an toàn: "**" trong nguồn đã bị chặn ở _check_tokens
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(py_src, mode="eval")    # CHỈ phân tích cú pháp; không bao giờ eval/compile
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise ExprError("cú pháp biểu thức không hợp lệ") from None
    _validate(tree.body, 1)
    return SafeExpr(src.strip(), tree.body)


def linspace_points(lo: float, hi: float, samples: int) -> list[float]:
    """samples+1 điểm cách đều từ lo đến hi, đầu mút đúng bằng lo và hi."""
    if samples < 1:
        raise ValueError("samples phải >= 1")
    return [lo if i == 0 else hi if i == samples else lo + (hi - lo) * (i / samples) for i in range(samples + 1)]


def check_on_range(fn: Callable[[float], float], x_lo: float, x_hi: float, y_lo: float, y_hi: float, *,
                   samples: int = cfg.EXPR_CHECK_SAMPLES, extra_x: Iterable[float] = ()) -> tuple[float, float]:
    """Kiểm hàm trước khi render: giá trị hữu hạn và nằm trong [y_lo, y_hi] tại mọi điểm mẫu trên [x_lo, x_hi].
    Trả (ymin, ymax) quan sát được. Lỗi thì ném ExprError nêu rõ x và y."""
    for name, v in (("x_lo", x_lo), ("x_hi", x_hi), ("y_lo", y_lo), ("y_hi", y_hi)):
        if not math.isfinite(v):
            raise ExprError(f"{name} phải là số hữu hạn")
    if not x_lo < x_hi or not y_lo < y_hi:
        raise ExprError("khoảng x và khoảng y phải có đầu nhỏ hơn cuối")
    tol = cfg.EXPR_Y_TOLERANCE
    ymin, ymax = math.inf, -math.inf
    for x in list(linspace_points(x_lo, x_hi, samples)) + list(extra_x):
        try:
            y = fn(x)
        except ExprError as e:
            raise ExprError(f"{e} (tại x = {x:g})") from None
        if y < y_lo - tol or y > y_hi + tol:
            raise ExprError(f"giá trị y = {y:g} tại x = {x:g} nằm ngoài khoảng [{y_lo:g}, {y_hi:g}]")
        ymin, ymax = min(ymin, y), max(ymax, y)
    return ymin, ymax


def simpson(fn: Callable[[float], float], a: float, b: float, steps: int = cfg.EXPR_INTEGRAL_STEPS) -> float:
    """Tích phân số bằng công thức Simpson (steps được làm chẵn). Dùng cho giá trị hiển thị của mẫu AreaUnderCurve."""
    n = steps + (steps % 2)
    h = (b - a) / n
    s = fn(a) + fn(b)
    for i in range(1, n):
        s += (4 if i % 2 else 2) * fn(a + i * h)
    return s * h / 3
