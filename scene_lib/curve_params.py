"""Kiểm tham số của hai mẫu cảnh dùng hàm số: AreaUnderCurve và GraphFunction (ADR-029, ADR-026). Thuần Python.

Hai hàm check_* chạy TRƯỚC khi dựng cảnh (ngay đầu __init__ của mẫu): kiểm kiểu dữ liệu, khoảng giá trị,
lọc token TeX của mọi chuỗi trong params, biên dịch `expr` bằng bộ đánh giá an toàn rồi kiểm hàm trên x_range
(hữu hạn và nằm trong y_range). Công thức hiển thị (expr_tex) và giá trị hiển thị (bảng giá trị, tích phân)
đều sinh từ CÙNG cây AST của `expr`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from pipeline import config as cfg
from pipeline.safe_expr import ExprError, SafeExpr, check_on_range, compile_expr, number_tex, simpson
from pipeline.sandbox import check_strings_for_tex


class ParamError(ValueError):
    """Tham số của mẫu cảnh không hợp lệ. Thông điệp bằng tiếng Việt."""


def _num(name: str, v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ParamError(f"{name} phải là một số")
    f = float(v)
    if not math.isfinite(f):
        raise ParamError(f"{name} phải là số hữu hạn")
    return f


def _pair(name: str, v: Any) -> tuple[float, float]:
    if isinstance(v, (str, bytes)) or not isinstance(v, (list, tuple)) or len(v) != 2:
        raise ParamError(f"{name} phải là cặp hai số, ví dụ (-3, 3)")
    lo, hi = _num(f"{name}[0]", v[0]), _num(f"{name}[1]", v[1])
    if not lo < hi:
        raise ParamError(f"{name}: số đầu phải nhỏ hơn số cuối")
    if hi - lo > cfg.CURVE_MAX_SPAN:
        raise ParamError(f"{name} rộng quá {cfg.CURVE_MAX_SPAN:g} đơn vị")
    return lo, hi


def _no_tex_tokens(params: dict) -> None:
    bad = check_strings_for_tex(params)
    if bad:
        raise ParamError("tham số chứa token TeX bị cấm: " + "; ".join(bad[:3]))


def _compile(expr: Any) -> SafeExpr:
    try:
        return compile_expr(expr)
    except ExprError as e:
        raise ParamError(f"expr không hợp lệ: {e}") from None


def _check_range(fn: SafeExpr, x_lo, x_hi, y_lo, y_hi, extra_x=()) -> None:
    try:
        check_on_range(fn, x_lo, x_hi, y_lo, y_hi, extra_x=extra_x)
    except ExprError as e:
        raise ParamError(f"hàm {fn.source!r} không dùng được: {e}") from None


# --------------------------------------------------------------------------
@dataclass(frozen=True)
class AreaSpec:
    fn: SafeExpr
    func: Callable[[float], float]     # hàm Python thường để Manim vẽ
    expr_tex: str                      # "y=..." sinh từ cây AST của expr
    integral_tex: str                  # "\int_{a}^{b} ... \,dx \approx V", V tính bằng Simpson trên chính hàm đó
    a: float
    b: float
    x_max: float
    y_max: float
    x_plot_end: float
    ns: tuple[int, ...]


def check_area_params(expr: Any, a: Any, b: Any, x_max: Any, y_max: Any, x_plot_end: Any, ns: Any) -> AreaSpec:
    _no_tex_tokens({"expr": expr, "a": a, "b": b, "x_max": x_max, "y_max": y_max,
                    "x_plot_end": x_plot_end, "ns": ns})
    a, b = _num("a", a), _num("b", b)
    x_max, y_max, x_end = _num("x_max", x_max), _num("y_max", y_max), _num("x_plot_end", x_plot_end)
    if not (0.0 <= a < b <= x_end <= x_max):
        raise ParamError("cần 0 <= a < b <= x_plot_end <= x_max")
    if not 0 < x_max <= cfg.CURVE_MAX_SPAN or not 0 < y_max <= cfg.CURVE_MAX_SPAN:
        raise ParamError(f"x_max và y_max phải nằm trong (0, {cfg.CURVE_MAX_SPAN:g}]")
    if isinstance(ns, (str, bytes)) or not isinstance(ns, (list, tuple)) or not 1 <= len(ns) <= cfg.AREA_MAX_NS:
        raise ParamError(f"ns phải là danh sách 1 đến {cfg.AREA_MAX_NS} số nguyên")
    ns_int: list[int] = []
    for n in ns:
        if isinstance(n, bool) or not isinstance(n, (int, float)) or not float(n).is_integer():
            raise ParamError("mỗi phần tử của ns phải là số nguyên")
        ns_int.append(int(n))
    if any(not 1 <= n <= cfg.AREA_MAX_RECTS for n in ns_int):
        raise ParamError(f"mỗi n phải trong khoảng 1 đến {cfg.AREA_MAX_RECTS}")
    if any(n2 <= n1 for n1, n2 in zip(ns_int, ns_int[1:])):
        raise ParamError("ns phải tăng dần")

    fn = _compile(expr)
    left_samples = [a + i * (b - a) / n for n in ns_int for i in range(n)]   # đúng các điểm mẫu của tổng hình chữ nhật
    _check_range(fn, 0.0, x_end, 0.0, y_max, extra_x=[a, b, *left_samples])
    value = simpson(fn, a, b)
    shown = round(value, 2) + 0.0                      # + 0.0 để -0.00 thành 0.00
    integral_tex = (r"\int_{" + number_tex(a) + "}^{" + number_tex(b) + "}" + fn.tex()
                    + r"\,dx\approx " + f"{shown:.2f}".replace(".", "{,}"))
    return AreaSpec(fn, fn.as_function(), fn.tex("y="), integral_tex, a, b, x_max, y_max, x_end, tuple(ns_int))


# --------------------------------------------------------------------------
@dataclass(frozen=True)
class GraphSpec:
    fn: SafeExpr
    func: Callable[[float], float]
    expr_tex: str
    x_range: tuple[float, float]
    y_range: tuple[float, float]
    points: tuple[float, ...]
    values: tuple[float, ...]          # y tại từng điểm, tính bằng chính fn


def check_graph_params(expr: Any, x_range: Any, y_range: Any, points: Any) -> GraphSpec:
    _no_tex_tokens({"expr": expr, "x_range": x_range, "y_range": y_range, "points": points})
    x_lo, x_hi = _pair("x_range", x_range)
    y_lo, y_hi = _pair("y_range", y_range)
    if isinstance(points, (str, bytes)) or not isinstance(points, (list, tuple)) or len(points) > cfg.GRAPH_MAX_POINTS:
        raise ParamError(f"points phải là danh sách tối đa {cfg.GRAPH_MAX_POINTS} số")
    pts = tuple(_num(f"points[{i}]", p) for i, p in enumerate(points))
    if any(not x_lo <= p <= x_hi for p in pts):
        raise ParamError("mỗi điểm trong points phải nằm trong x_range")
    fn = _compile(expr)
    _check_range(fn, x_lo, x_hi, y_lo, y_hi, extra_x=pts)
    values = tuple(fn(p) for p in pts)
    return GraphSpec(fn, fn.as_function(), fn.tex("y="), (x_lo, x_hi), (y_lo, y_hi), pts, values)
