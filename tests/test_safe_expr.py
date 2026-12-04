"""Bộ đánh giá biểu thức an toàn (ADR-029). Thuần Python, không cần Manim.
Nhóm "tấn công": mọi đầu vào độc hại hoặc sai phải bị từ chối bằng ExprError, không bao giờ thực thi mã."""
import ast
import builtins
import math
from pathlib import Path

import pytest

from pipeline import config as cfg
from pipeline import safe_expr
from pipeline.safe_expr import (ExprError, SafeExpr, check_on_range, compile_expr, linspace_points,
                                number_tex, simpson)
from pipeline.sandbox import tex_violations


def value(src, x=0.0):
    return compile_expr(src)(x)


# ---------------------------------------------------------------- đúng
@pytest.mark.parametrize("src,x,expected", [
    ("x^2", 3, 9.0),
    ("x^2-1", 2, 3.0),
    ("-x^2", 3, -9.0),                 # -(x^2), đúng quy ước toán
    ("(-x)^2", 3, 9.0),
    ("2^3^2", 0, 512.0),               # ^ kết hợp phải: 2^(3^2)
    ("2^-1", 0, 0.5),
    ("x*-2", 3, -6.0),
    ("+x", 2, 2.0),
    ("x^(1/2)", 9, 3.0),
    ("sqrt(x)+1", 4, 3.0),
    ("1/x", 4, 0.25),
    ("0.5*x", 4, 2.0),
    (".5*x", 4, 2.0),
    ("3 * x ^ 2 - 2 * x + 1", 2, 9.0),  # khoảng trắng tùy ý
    ("sin(x)", math.pi / 2, 1.0),
    ("cos(0)", 0, 1.0),
    ("tan(0)", 0, 0.0),
    ("exp(x)", 0, 1.0),
    ("e^x", 1, math.e),
    ("ln(e)", 0, 1.0),
    ("abs(x)", -3, 3.0),
    ("2*pi", 0, 2 * math.pi),
    ("7", 123, 7.0),                   # hằng số cũng là biểu thức hợp lệ
    ("(x+1)*(x-1)", 3, 8.0),
    ("x^12", 1, 1.0),                  # đúng bằng trần số mũ
])
def test_valid_expressions_evaluate_correctly(src, x, expected):
    assert value(src, x) == pytest.approx(expected, abs=1e-9)


def test_constants_and_names_are_exact():
    assert value("pi") == math.pi and value("e") == math.e
    for bad in ("Pi", "PI", "E", "X^2", "SIN(x)", "Sin(x)"):
        with pytest.raises(ExprError):
            compile_expr(bad)


def test_exponent_cap_is_config_value():
    assert cfg.EXPR_MAX_EXPONENT == 12.0
    with pytest.raises(ExprError, match="số mũ"):
        compile_expr("x^13")
    with pytest.raises(ExprError, match="số mũ"):
        compile_expr("x^-13")


# ---------------------------------------------------------------- tex cùng cây AST
@pytest.mark.parametrize("src,tex", [
    ("x^2", "y=x^{2}"),
    ("x^2-1", "y=x^{2}-1"),
    ("-x^2+4", "y=-x^{2}+4"),
    ("2*x+1", "y=2x+1"),
    ("3*x^2-2*x+1", "y=3x^{2}-2x+1"),
    ("0.25*x", "y=0{,}25x"),
    ("x^(1/2)", r"y=x^{\frac{1}{2}}"),
    ("1/(x+1)", r"y=\frac{1}{x+1}"),
    ("(x+1)/(x-1)", r"y=\frac{x+1}{x-1}"),
    ("sin(x)^2", r"y=\left(\sin\left(x\right)\right)^{2}"),
    ("2*sin(x)", r"y=2\sin\left(x\right)"),
    ("exp(-x^2)", r"y=e^{-x^{2}}"),
    ("2*3^x", r"y=2\cdot 3^{x}"),          # không viết liền "23^x"
    ("-(x+1)", r"y=-\left(x+1\right)"),
    ("x-(1-x)", r"y=x-\left(1-x\right)"),
    ("sqrt(x^2+1)", r"y=\sqrt{x^{2}+1}"),
    ("abs(x-2)^2", r"y=\left|x-2\right|^{2}"),
    ("x^2^3", "y=x^{2^{3}}"),
    ("(x^2)^3", r"y=\left(x^{2}\right)^{3}"),
])
def test_tex_is_generated_from_the_tree(src, tex):
    assert compile_expr(src).tex("y=") == tex


def test_tex_and_value_share_one_tree():
    """Sửa một nút của cây thì CẢ giá trị lẫn công thức TeX đổi theo: chứng tỏ cùng một nguồn."""
    fn = compile_expr("x^2")
    assert fn(2) == 4.0 and fn.tex() == "x^{2}"
    fn._root.right.value = 3                      # đổi số mũ trong chính cây AST
    assert fn(2) == 8.0 and fn.tex() == "x^{3}"


@pytest.mark.parametrize("src", ["x^2", "sin(x)^2", "exp(-x^2)", "abs(x-2)^2", "(x+1)/(x-1)", "2*pi*x", "sqrt(x)+ln(x+1)"])
def test_generated_tex_passes_tex_filter(src):
    assert tex_violations(compile_expr(src).tex("y=")) == []


def test_number_tex_uses_vietnamese_decimal_comma():
    assert number_tex(0.5) == "0{,}5" and number_tex(3) == "3" and number_tex(3.0) == "3" and number_tex(0) == "0"
    assert number_tex(100.25) == "100{,}25" and number_tex(10.0) == "10"


# ---------------------------------------------------------------- tấn công
ATTACKS = [
    "__import__('os').system('ls')",           # nhập mô-đun
    "__import__('os')",
    "x.__class__",                              # truy cập thuộc tính
    "x.real",
    "().__class__.__bases__",
    "foo(x)",                                   # tên/hàm không được phép
    "open('/etc/passwd')",
    "eval('1')",
    "exec('1')",
    "globals()",
    "lambda x: x",                              # lambda
    "(lambda: 1)()",
    "[i for i in x]",                           # comprehension
    "{i: i for i in x}",
    "(i for i in x)",
    "x if x else 1",                            # biểu thức điều kiện
    "9**9**9",                                  # tháp lũy thừa (dạng **)
    "9^9^9",
    "10^10^10",
    "99999999999999999999",                     # số rất lớn
    "1" + "0" * 50,
    "1e999",
    "1e5",                                      # ký hiệu khoa học không hỗ trợ
    "0.1234567",                                # quá 6 chữ số thập phân
    "12345678",                                 # quá 7 chữ số nguyên
    "007",
    "x" * 500,                                  # chuỗi rất dài
    "1+" * 200 + "1",
    "(" * 1000 + "x" + ")" * 1000,             # ngoặc lồng rất sâu (và quá dài)
    "(" * 60 + "x" + ")" * 60,                  # ngoặc lồng sâu nhưng chưa quá dài
    "-" * 100 + "x",
    "x＋1",                                      # dấu cộng toàn chiều rộng
    "ｘ^2",                                      # chữ x toàn chiều rộng
    "х^2",                                      # chữ х của bảng chữ cái Cyrillic
    "x²",
    "x−1",                                      # dấu trừ Unicode U+2212
    "x\u200b+1",                                # ký tự rộng bằng không
    "x\u00a0+1",                                # khoảng trắng không ngắt
    "٣*x",                                      # chữ số Ả Rập-Ấn Độ
    "x\ny",                                     # xuống dòng
    "x\t+1",
    "2x",                                       # nhân ngầm
    "2(x+1)",
    "(x+1)(x-1)",
    "x(2)",
    "x2",
    "xx",
    "sin(x)cos(x)",
    "pi x",
    "2 pi",
    "sin x",                                    # hàm thiếu ngoặc
    "sin",
    "sin()",
    "sin(x,2)",
    "x,1",
    "x**2",                                     # ** không được dùng
    "x//2",
    "x%2",
    "x@2",
    "x&1",
    "x|1",
    "x<<1",
    "~x",
    "not x",
    "x and 1",
    "x==1",
    "x=1",
    "x<1",
    "x!",
    "x[0]",
    "x.y",
    "1.",
    "1.2.3",
    "'a'",
    '"a"',
    "f'{x}'",
    "x;1",
    "x#1",
    "True",
    "None",
    "1j",
    "log(x)",
    "x^^2",
    "x+",
    "*x",
    "()",
    "(x",
    "x)",
    "",
    "   ",
    "sin(x)(x)",
    "e(2)",
    "pi(2)",
    "x^(1/0)",                                  # lỗi ngay khi biên dịch (số mũ hằng)
    r"\input{/etc/passwd}",
    "x^2 \\openin1=x",
]


@pytest.mark.parametrize("src", ATTACKS)
def test_attack_is_rejected(src):
    with pytest.raises(ExprError):
        compile_expr(src)


@pytest.mark.parametrize("bad", [None, 5, 2.5, b"x", ["x"], ("x",), {"x": 1}, object()])
def test_non_string_input_is_rejected(bad):
    with pytest.raises(ExprError, match="chuỗi"):
        compile_expr(bad)


@pytest.mark.parametrize("src,fragment", [
    ("2x", "dấu *"),
    ("2(x+1)", "dấu *"),
    ("x**2", "**"),
    ("foo(x)", "không được phép"),
    ("log(x)", "ln"),
    ("x²", "U+00B2"),
    ("x" * 500, "quá dài"),
    ("(" * 9 + "x" + ")" * 9, "ngoặc lồng"),
    ("sin x", "sin(...)"),
    ("12345678", "quá lớn"),
    ("0.1234567", "thập phân"),
])
def test_error_messages_are_vietnamese_and_specific(src, fragment):
    with pytest.raises(ExprError) as ei:
        compile_expr(src)
    assert fragment in str(ei.value)
    assert "Traceback" not in str(ei.value)


def test_length_is_checked_before_anything_else():
    # chuỗi 1 triệu ký tự phải bị từ chối ngay, không tạo token, không gọi parser
    with pytest.raises(ExprError, match="quá dài"):
        compile_expr("(" * 1_000_000)


def test_paren_depth_limit_is_exact():
    n = cfg.EXPR_MAX_PAREN_DEPTH
    assert value("(" * n + "x" + ")" * n, 5) == 5.0
    with pytest.raises(ExprError, match="ngoặc lồng"):
        compile_expr("(" * (n + 1) + "x" + ")" * (n + 1))


def test_token_limit():
    ok = "+".join(["x"] * 12)                        # 23 token
    assert len(ok) < cfg.EXPR_MAX_CHARS and compile_expr(ok)(1) == 12.0
    with pytest.raises(ExprError, match="quá phức tạp"):
        compile_expr("+".join(["x"] * 31))           # 61 token


def test_ast_depth_limit():
    assert compile_expr("+".join(["x"] * 12))(1) == 12.0
    with pytest.raises(ExprError, match="lồng quá sâu"):
        compile_expr("+".join(["x"] * 30))           # 59 token, cây lệch trái sâu 30 tầng


def test_limits_come_from_config():
    assert (cfg.EXPR_MAX_CHARS, cfg.EXPR_MAX_TOKENS, cfg.EXPR_MAX_PAREN_DEPTH, cfg.EXPR_MAX_AST_DEPTH) == (120, 60, 8, 24)
    assert (cfg.EXPR_MAX_INT_DIGITS, cfg.EXPR_MAX_DECIMALS, cfg.EXPR_CHECK_SAMPLES) == (7, 6, 400)


def test_attack_never_reaches_eval_or_exec(monkeypatch):
    """Dù biểu thức hợp lệ hay độc hại, bộ đánh giá không gọi eval/exec của Python."""
    calls = []

    def boom(*a, **k):
        calls.append(a)
        raise AssertionError("eval/exec bị gọi")

    real_eval, real_exec = builtins.eval, builtins.exec
    builtins.eval, builtins.exec = boom, boom
    try:
        for src in ("x^2+1", "sin(x)*2", "__import__('os')", "lambda: 1", "9^9^9"):
            try:
                compile_expr(src)(1.5)
            except ExprError:
                pass
    finally:
        builtins.eval, builtins.exec = real_eval, real_exec
    assert calls == []


def test_source_never_uses_eval_exec_compile_sympify_parse_expr():
    tree = ast.parse(Path(safe_expr.__file__).read_text(encoding="utf-8"))
    banned_calls = {"eval", "exec", "compile", "sympify", "parse_expr", "__import__", "getattr", "setattr"}
    found = []
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in n.names] + [getattr(n, "module", None) or ""]
            assert not any(m.split(".")[0] in ("sympy", "numpy") for m in mods), mods
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Name) and f.id in banned_calls:
                found.append(f.id)
            if isinstance(f, ast.Attribute) and f.attr in banned_calls:
                if not (f.attr == "compile" and isinstance(f.value, ast.Name) and f.value.id == "re"):   # re.compile là hợp lệ
                    found.append(f.attr)
    assert found == []


# ---------------------------------------------------------------- lúc tính
def test_division_by_zero_and_domain_errors_are_expr_errors():
    for src, x in (("1/x", 0), ("sqrt(x)", -1), ("ln(x)", 0), ("ln(x)", -2), ("(-8)^x", 0.5), ("0^x", -1.0),
                   ("1/(x-1)", 1), ("x^(1/x)", 0), ("exp(x)", 800), ("exp(x)^12", 100), ("x^12*x^12", 1e30)):
        with pytest.raises(ExprError):
            value(src, x)


def test_dynamic_exponent_cap_applies_at_runtime():
    fn = compile_expr("2^x")
    assert fn(12) == 4096.0
    with pytest.raises(ExprError, match="số mũ"):
        fn(13)


def test_call_with_bad_x():
    fn = compile_expr("x+1")
    for bad in (math.nan, math.inf, -math.inf, "abc", None, [1]):
        with pytest.raises(ExprError):
            fn(bad)
    assert fn(True) == 2.0 and fn(2) == 3.0 and fn("2.5") == 3.5      # số hợp lệ ở nhiều dạng


def test_safeexpr_has_function_wrapper_and_metadata():
    fn = compile_expr("  2*x+1 ")
    assert isinstance(fn, SafeExpr) and fn.source == "2*x+1" and fn.uses_variable
    f = fn.as_function()
    assert f(3) == 7.0 and callable(f)
    assert not compile_expr("2*pi").uses_variable


# ---------------------------------------------------------------- kiểm trên x_range
def test_check_on_range_returns_extremes():
    lo, hi = check_on_range(compile_expr("x^2"), -3, 3, -2, 10)
    assert lo == 0.0 and hi == 9.0


def test_check_on_range_division_by_zero_in_range():
    with pytest.raises(ExprError, match="chia cho 0"):
        check_on_range(compile_expr("1/x"), -1, 1, -1e9, 1e9)      # điểm giữa của lưới đúng bằng 0
    with pytest.raises(ExprError, match="tại x"):
        check_on_range(compile_expr("1/(x-2)"), 0, 4, -1e9, 1e9)


def test_check_on_range_rejects_out_of_y_range_and_domain():
    with pytest.raises(ExprError, match="nằm ngoài"):
        check_on_range(compile_expr("x^2"), -3, 3, -2, 8)           # y=9 tại x=-3
    with pytest.raises(ExprError):
        check_on_range(compile_expr("sqrt(x)"), -1, 2, -5, 5)
    with pytest.raises(ExprError, match="nằm ngoài"):
        check_on_range(compile_expr("tan(x)"), -3, 3, -2, 8)        # cực điểm tại pi/2
    with pytest.raises(ExprError):
        check_on_range(compile_expr("ln(x)"), 0, 3, -9, 9)


def test_check_on_range_extra_points_and_bad_arguments():
    fn = compile_expr("1/(x-0.123)")
    with pytest.raises(ExprError, match="chia cho 0"):
        check_on_range(fn, 1, 2, -1e9, 1e9, extra_x=[0.123])        # điểm phụ nằm ngoài lưới vẫn được kiểm
    for args in ((3, 3, 0, 1), (4, 3, 0, 1), (0, 1, 1, 1), (0, 1, 2, 1), (math.nan, 1, 0, 1), (0, math.inf, 0, 1)):
        with pytest.raises(ExprError):
            check_on_range(compile_expr("x"), *args)


def test_check_on_range_tolerance_allows_rounding_at_boundary():
    check_on_range(compile_expr("x-1"), 1, 3, 0, 2)                 # y(1)=0, y(3)=2 đúng biên


def test_linspace_points_endpoints_exact():
    pts = linspace_points(-3.0, 3.0, 400)
    assert len(pts) == 401 and pts[0] == -3.0 and pts[-1] == 3.0 and pts[200] == 0.0
    with pytest.raises(ValueError):
        linspace_points(0, 1, 0)


def test_simpson():
    assert simpson(compile_expr("x^2"), 0, 3) == pytest.approx(9.0, abs=1e-9)
    assert simpson(compile_expr("sin(x)"), 0, math.pi) == pytest.approx(2.0, abs=1e-9)
    assert simpson(compile_expr("2*x+1"), 0, 3, steps=3) == pytest.approx(12.0, abs=1e-9)   # steps lẻ được làm chẵn


def test_domain_error_messages_are_specific():
    with pytest.raises(ExprError, match="căn bậc hai của số âm"):
        value("sqrt(x)", -1)
    with pytest.raises(ExprError, match="ln của số không dương"):
        value("ln(x)", 0)
