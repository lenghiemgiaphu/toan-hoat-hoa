"""Kiểm tham số của AreaUnderCurve và GraphFunction (ADR-029, ADR-026). Thuần Python, không cần Manim."""
import re

import pytest

from pipeline import config as cfg
from pipeline.safe_expr import compile_expr
from pipeline.scene_lib import catalog
from pipeline.scene_lib.curve_params import ParamError, check_area_params, check_graph_params

AREA = dict(expr="x^2", a=0.0, b=3.0, x_max=4.0, y_max=10.0, x_plot_end=3.1, ns=(6, 12, 24))
GRAPH = dict(expr="x^2-1", x_range=(-3, 3), y_range=(-2, 8), points=(-2, 0, 2))


def area(**kw):
    return check_area_params(**{**AREA, **kw})


def graph(**kw):
    return check_graph_params(**{**GRAPH, **kw})


# ---------------------------------------------------------------- AreaUnderCurve
def test_area_defaults_are_valid_and_text_comes_from_expr():
    s = area()
    assert s.expr_tex == "y=x^{2}"
    assert s.integral_tex == r"\int_{0}^{3}x^{2}\,dx\approx 9{,}00"
    assert s.ns == (6, 12, 24) and s.func(3) == 9.0
    assert (s.a, s.b, s.x_max, s.y_max, s.x_plot_end) == (0.0, 3.0, 4.0, 10.0, 3.1)


def test_area_other_expression_changes_formula_and_value_together():
    s = area(expr="0.5*x+1", y_max=4.0, x_plot_end=3.0)
    assert s.expr_tex == "y=0{,}5x+1"
    assert s.integral_tex == r"\int_{0}^{3}0{,}5x+1\,dx\approx 5{,}25"      # 0,25*3^2 + 3
    assert s.func(2) == 2.0


def test_area_accepts_json_style_lists_and_integral_floats():
    s = area(ns=[6.0, 12, 24], a=0, b=3)
    assert s.ns == (6, 12, 24)


@pytest.mark.parametrize("kw,fragment", [
    (dict(expr="__import__('os')"), "expr"),
    (dict(expr="2x"), "dấu *"),
    (dict(expr="x^2", ns=[1, 2, 3, 4]), "ns"),
    (dict(ns=[]), "ns"),
    (dict(ns="6"), "ns"),
    (dict(ns=[12, 6]), "tăng dần"),
    (dict(ns=[6, 6]), "tăng dần"),
    (dict(ns=[0]), "n"),
    (dict(ns=[41]), "n"),
    (dict(ns=[True]), "số nguyên"),
    (dict(ns=[2.5]), "số nguyên"),
    (dict(a=-1), "0 <= a"),
    (dict(a=3.0, b=3.0), "0 <= a"),
    (dict(b=9.0), "0 <= a"),
    (dict(x_max=3.0), "0 <= a"),
    (dict(x_max=25.0, x_plot_end=3.1), "20"),
    (dict(y_max=5.0), "nằm ngoài"),             # x^2 vượt 5 trên [0, 3.1]
    (dict(a="0"), "số"),
    (dict(b=float("nan")), "hữu hạn"),
    (dict(x_max=float("inf")), "hữu hạn"),
    (dict(y_max=True), "số"),
    (dict(expr="x-5"), "nằm ngoài"),            # âm trên [0, x_plot_end]
    (dict(expr="1/x"), "chia cho 0"),           # x = 0 nằm trong [0, x_plot_end]
])
def test_area_rejects(kw, fragment):
    with pytest.raises(ParamError) as ei:
        area(**kw)
    assert fragment in str(ei.value), str(ei.value)


def test_area_rejects_tex_tokens_in_any_param():
    for kw in (dict(ns=[r"\input{x}"]), dict(expr=r"\input{/etc/passwd}"), dict(a=r"\openin1=x")):
        with pytest.raises(ParamError, match="TeX"):
            area(**kw)


def test_area_checks_the_rectangle_sample_points():
    # x = 1,5 là điểm mẫu trái của n = 6 trên [0, 3] nhưng KHÔNG nằm trên lưới 400 khoảng của [0, 3,1]
    with pytest.raises(ParamError, match="chia cho 0"):
        area(expr="(abs(x-1.5)/(x-1.5))^2", ns=[6], y_max=20.0)    # bằng 1 ở mọi nơi, trừ 0/0 tại x = 1,5


# ---------------------------------------------------------------- GraphFunction
def test_graph_defaults_are_valid_and_values_come_from_fn():
    s = graph()
    assert s.expr_tex == "y=x^{2}-1"
    assert s.points == (-2.0, 0.0, 2.0) and s.values == (3.0, -1.0, 3.0)
    assert s.x_range == (-3.0, 3.0) and s.y_range == (-2.0, 8.0)


def test_graph_other_expression_changes_label_and_table_together():
    s = graph(expr="2*sin(x)", x_range=(-6, 6), y_range=(-3, 3), points=(0, 1.5))
    assert s.expr_tex == r"y=2\sin\left(x\right)"
    assert s.values[0] == 0.0 and s.values[1] == pytest.approx(2 * 0.9974949866, abs=1e-9)


@pytest.mark.parametrize("kw,fragment", [
    (dict(expr="1/x"), "nằm ngoài"),
    (dict(expr="x^2", y_range=(-2, 8)), "nằm ngoài"),
    (dict(expr="sqrt(x)", x_range=(-1, 3), y_range=(-5, 5), points=(1,)), "không dùng được"),
    (dict(points=(5,)), "x_range"),
    (dict(points=(1, 2, 3, 4, 5)), "tối đa 4"),
    (dict(points="abc"), "points"),
    (dict(x_range=(0, 40)), "20"),
    (dict(y_range=(0, 40)), "20"),
    (dict(x_range=(3, -3)), "đầu"),
    (dict(x_range=(1, 1)), "đầu"),
    (dict(x_range="ab"), "cặp"),
    (dict(x_range=(0,)), "cặp"),
    (dict(y_range=[0, "8"]), "số"),
    (dict(expr="x**2"), "expr"),
    (dict(expr="3x"), "dấu *"),
    (dict(expr=None), "expr"),
])
def test_graph_rejects(kw, fragment):
    with pytest.raises(ParamError) as ei:
        graph(**kw)
    assert fragment in str(ei.value), str(ei.value)


def test_graph_rejects_tex_tokens():
    for kw in (dict(x_range=(r"\openin1", 3)), dict(points=[r"\input{x}"]), dict(expr=r"x^2\write18")):
        with pytest.raises(ParamError, match="TeX"):
            graph(**kw)


def test_graph_division_by_zero_inside_range():
    with pytest.raises(ParamError, match="chia cho 0"):
        graph(expr="abs(x)/x", x_range=(-1, 1), y_range=(-2, 2), points=(0.5,))   # +-1 ở mọi nơi, trừ 0/0 tại x = 0


# ---------------------------------------------------------------- tài liệu của mẫu (catalog) khớp mã
def _entry(template_id):
    return next(t for t in catalog.load_catalog() if t["id"] == template_id)


@pytest.mark.parametrize("tid", ["AreaUnderCurve", "GraphFunction"])
def test_catalog_documents_expr_not_func(tid):
    t = _entry(tid)
    assert 'expr="' in t["signature"]
    for old in ("func=", "expr_tex", "exact_tex", "lambda"):
        assert old not in t["signature"], (tid, old)
    rules = " ".join(t["usage_rules"])
    assert "expr" in rules and "dấu *" in rules and "không dùng **" in rules
    assert len(t["usage_rules"]) >= 3


@pytest.mark.parametrize("tid", ["AreaUnderCurve", "GraphFunction"])
def test_expressions_quoted_in_usage_rules_are_valid(tid):
    """Ví dụ nêu trong tài liệu mẫu (sẽ vào prompt PLANNER) phải biên dịch được; chỉ "2x" là phản ví dụ cố ý."""
    first = _entry(tid)["usage_rules"][0]
    examples = [e for e in re.findall(r'"([^"]+)"', first) if e != "2x"]
    assert len(examples) >= 3
    for e in examples:
        assert compile_expr(e), e


def test_defaults_in_signature_match_the_code_defaults():
    sig = _entry("AreaUnderCurve")["signature"]
    for frag in ('expr="x^2"', "a=0.0", "b=3.0", "x_max=4.0", "y_max=10.0", "x_plot_end=3.1", "ns=(6, 12, 24)"):
        assert frag in sig
    # mặc định của chữ ký phải qua được kiểm tham số
    check_area_params("x^2", 0.0, 3.0, 4.0, 10.0, 3.1, (6, 12, 24))
    check_graph_params("x^2-1", (-3, 3), (-2, 8), (-2, 0, 2))


def test_limits_from_config():
    assert (cfg.CURVE_MAX_SPAN, cfg.AREA_MAX_RECTS, cfg.AREA_MAX_NS, cfg.GRAPH_MAX_POINTS) == (20.0, 40, 3, 4)
