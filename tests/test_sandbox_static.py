"""Kiểm tĩnh sandbox (AST-01..AST-10, bộ lọc TeX). Thuần Python, không cần Manim.
Nhắc lại: AST allowlist KHÔNG phải ranh giới bảo mật (ADR-026); test này chỉ khóa hành vi lọc sớm."""
import pytest

from pipeline import config as cfg
from pipeline import sandbox
from pipeline.sandbox import check_code, check_strings_for_tex, tex_violations

HEAD = '"""Cảnh."""\nfrom manim import *\nfrom scene_lib import *\n'
GOOD = HEAD + '''import numpy as np
import math


class Scene_1(VnScene):
    def helper(self, x):
        return x * 2

    def construct(self):
        t = self.title("Tiêu đề")
        ax = Axes(x_range=[0, 4, 1])
        label = MathTex(r"y=x^2", font_size=44)
        place_left(ax)
        place_right(label)
        self.play(Create(ax), Write(label), run_time=1.0)
        self.checkpoint()
        self.play(FadeOut(label), run_time=0.5)
        self.checkpoint(self.at(0.5))
        for i in range(3):
            self.add(Dot(ax.c2p(i, np.sqrt(i) + math.pi)))
        self.end_at()
'''


def body(*lines, cls="Scene_1", extra_head=""):
    src = HEAD + extra_head + f"\nclass {cls}(VnScene):\n    def construct(self):\n"
    src += "".join(f"        {l}\n" for l in lines) + "        self.end_at()\n"
    return src


def rules(res):
    return {v.rule for v in res.violations}


def test_good_code_passes():
    r = check_code(GOOD, "Scene_1")
    assert r.ok and r.error_class is None and r.violations == (), r.evidence()


# ---- SYNTAX / AST-10 ----
def test_syntax_error_class():
    r = check_code("class Scene_1(VnScene:\n  pass", "Scene_1")
    assert not r.ok and r.error_class == "SYNTAX_ERROR" and "cú pháp" in r.evidence()


def test_nul_byte_rejected():
    assert check_code("x = 1\x00", "Scene_1").error_class == "SYNTAX_ERROR"


def test_size_limits_ast10():
    big_lines = HEAD + "\nclass Scene_1(VnScene):\n    def construct(self):\n" + "        pass\n" * 300
    r = check_code(big_lines, "Scene_1")
    assert r.error_class == "AST_VIOLATION" and rules(r) == {"AST-10"}
    big_bytes = HEAD + "\nclass Scene_1(VnScene):\n    def construct(self):\n        x = '" + "a" * 13000 + "'\n"
    assert rules(check_code(big_bytes, "Scene_1")) == {"AST-10"}


# ---- AST-01 import ----
@pytest.mark.parametrize("imp", [
    "import os", "import sys", "import subprocess", "import socket", "import requests",
    "import sympy", "from sympy import symbols", "import sympy as sp", "from sympy import *",
    "import importlib", "from os import path", "import pathlib", "import numpy.lib",
    "from numpy.lib import npyio", "from manim.utils.file_ops import open_file", "import manim.utils",
    "from . import x", "from .scene_lib import y", "from math import *", "from numpy import *",
    "import numpy as os", "import math as m", "import json", "import random",
])
def test_ast01_forbidden_imports(imp):
    r = check_code(body("pass", extra_head=imp + "\n"), "Scene_1")
    assert not r.ok and "AST-01" in rules(r), (imp, r.evidence())


@pytest.mark.parametrize("imp", ["import numpy as np", "import numpy", "import math", "from math import sqrt, pi",
                                 "from numpy import array, linspace", "from manim import Circle"])
def test_ast01_allowed_imports(imp):
    r = check_code(body("pass", extra_head=imp + "\n"), "Scene_1")
    assert r.ok, (imp, r.evidence())


def test_import_inside_function_is_still_checked():
    r = check_code(body("import os", "os.system('x')"), "Scene_1")
    assert "AST-01" in rules(r)


# ---- AST-02 tên cấm / getattr ----
@pytest.mark.parametrize("stmt", [
    "open('/etc/passwd')", "eval('1+1')", "exec('x=1')", "compile('1','a','eval')", "__import__('os')",
    "globals()", "locals()", "input()", "vars(self)", "dir(self)", "breakpoint()", "exit()", "quit()",
    "x = builtins", "x = __builtins__", "f = open", "open = 3",
])
def test_ast02_banned_names(stmt):
    r = check_code(body(stmt), "Scene_1")
    assert not r.ok and rules(r) & {"AST-02", "AST-03"}, (stmt, r.evidence())


@pytest.mark.parametrize("stmt", [
    "getattr(self, name)", "getattr(self, 'a' + 'b')", "setattr(self, f'x{1}', 1)", "g = getattr",
    "getattr(self)", "delattr(self, n)", "getattr(self, '__class__')", "getattr(self, 'os')",
    "setattr(self, 'target_duration', 1)", "getattr(self, '1bad')",
])
def test_ast02_dynamic_getattr_forbidden(stmt):
    r = check_code(body(stmt), "Scene_1")
    assert not r.ok and rules(r) & {"AST-02", "AST-03"}, (stmt, r.evidence())


def test_getattr_with_constant_identifier_allowed():
    assert check_code(body("x = getattr(self, 'mobjects')"), "Scene_1").ok


# ---- AST-03 dunder / mô-đun hệ thống ----
@pytest.mark.parametrize("stmt", [
    "x = self.__class__", "x = ().__class__.__bases__", "x = self.__dict__", "y = __name__",
    "x = '{0.__class__}'.format(self)", "import_ = self.os", "x = np.sys", "z = self.subprocess",
    "x = os", "x = sys.modules",
])
def test_ast03_dunder_and_system_modules(stmt):
    r = check_code(body(stmt), "Scene_1")
    assert not r.ok and "AST-03" in rules(r), (stmt, r.evidence())


def test_ast03_dunder_function_name_and_init_forbidden():
    src = HEAD + "\nclass Scene_1(VnScene):\n    def __init__(self):\n        super().__init__()\n    def construct(self):\n        self.end_at()\n"
    r = check_code(src, "Scene_1")
    assert "AST-03" in rules(r)


# ---- AST-04 numpy I/O ----
@pytest.mark.parametrize("stmt", [
    "np.load('x.npy')", "np.save('x', a)", "np.savetxt('x', a)", "np.loadtxt('x')", "np.genfromtxt('x')",
    "np.fromfile('x')", "a.tofile('x')", "a.dump('x')", "np.memmap('x')", "np.ctypeslib.load_library('a','b')",
    "np.f2py", "np.DataSource().open('x')", "np.fromregex('x', 'r', 'f')", "np.lib.npyio", "np.testing.x",
])
def test_ast04_numpy_io(stmt):
    r = check_code(body(stmt, extra_head="import numpy as np\n"), "Scene_1")
    assert not r.ok and "AST-04" in rules(r), (stmt, r.evidence())


def test_ast04_from_numpy_import_load_forbidden():
    r = check_code(body("pass", extra_head="from numpy import load\n"), "Scene_1")
    assert "AST-04" in rules(r)


# ---- AST-05 Manim rủi ro ----
@pytest.mark.parametrize("stmt", [
    "Code(file_name='/etc/passwd')", "ImageMobject('a.png')", "SVGMobject('a.svg')", "self.add_sound('a.wav')",
    "config.frame_rate = 60", "x = config", "with tempconfig({}): pass", "TexTemplate()", "TexTemplateLibrary.ctex",
    "t.add_to_preamble('x')", "x = manim.config",
])
def test_ast05_manim_risky(stmt):
    r = check_code(body(stmt, extra_head="import manim\n"), "Scene_1")
    assert not r.ok and rules(r) & {"AST-05", "AST-08"}, (stmt, r.evidence())


def test_ast05_import_of_risky_name():
    assert "AST-05" in rules(check_code(body("pass", extra_head="from manim import config\n"), "Scene_1"))


@pytest.mark.parametrize("kw", ["tex_template=x", "tex_environment='x'"])
def test_banned_tex_keywords(kw):
    r = check_code(body(f"MathTex('x', {kw})"), "Scene_1")
    assert "AST-09" in rules(r)


# ---- AST-06 cấu trúc module ----
@pytest.mark.parametrize("src,why", [
    (HEAD + "x = 1\nclass Scene_1(VnScene):\n    def construct(self):\n        self.end_at()\n", "gán cấp module"),
    (HEAD + "def f():\n    pass\nclass Scene_1(VnScene):\n    def construct(self):\n        self.end_at()\n", "hàm cấp module"),
    (HEAD + "print('hi')\nclass Scene_1(VnScene):\n    def construct(self):\n        self.end_at()\n", "gọi hàm cấp module"),
    (HEAD + "@dec\nclass Scene_1(VnScene):\n    def construct(self):\n        self.end_at()\n", "decorator class"),
    (HEAD + "class Scene_1(VnScene, metaclass=Meta):\n    def construct(self):\n        self.end_at()\n", "metaclass"),
    (HEAD + "class Scene_1(VnScene):\n    class Inner:\n        pass\n    def construct(self):\n        self.end_at()\n", "class lồng"),
    (HEAD + "class Scene_1(VnScene):\n    @staticmethod\n    def f():\n        pass\n    def construct(self):\n        self.end_at()\n", "decorator hàm"),
    (HEAD, "không có class"),
    (HEAD + "class Scene_1(VnScene):\n    def construct(self):\n        self.end_at()\nclass Scene_2(VnScene):\n    def construct(self):\n        self.end_at()\n", "hai class"),
])
def test_ast06_structure(src, why):
    r = check_code(src, "Scene_1")
    assert not r.ok and "AST-06" in rules(r), (why, r.evidence())


def test_docstring_only_first_statement_allowed():
    assert check_code('"""doc"""\nfrom manim import *\nfrom scene_lib import *\nclass Scene_1(VnScene):\n    def construct(self):\n        self.end_at()\n', "Scene_1").ok
    r = check_code(HEAD + '"""không phải docstring"""\nclass Scene_1(VnScene):\n    def construct(self):\n        self.end_at()\n', "Scene_1")
    assert "AST-06" in rules(r)


# ---- AST-07 tên lớp, base, construct, T ----
def test_ast07_class_name_must_match():
    r = check_code(body("pass", cls="Scene_2"), "Scene_1")
    assert "AST-07" in rules(r) and "Scene_1" in r.evidence()
    assert check_code(body("pass", cls="Scene_2"), "Scene_2").ok


@pytest.mark.parametrize("bases", ["Scene", "object", "VnScene, object", "manim.Scene", ""])
def test_ast07_bases_must_be_exactly_vnscene(bases):
    head = f"class Scene_1({bases}):" if bases else "class Scene_1:"
    r = check_code(HEAD + head + "\n    def construct(self):\n        self.end_at()\n", "Scene_1")
    assert not r.ok and "AST-07" in rules(r), r.evidence()


@pytest.mark.parametrize("sig", ["def construct(self, x):", "def construct(self, *a):", "def construct(self, **k):", "def construct():"])
def test_ast07_construct_signature(sig):
    r = check_code(HEAD + f"class Scene_1(VnScene):\n    {sig}\n        pass\n", "Scene_1")
    assert "AST-07" in rules(r)


def test_ast07_missing_construct():
    r = check_code(HEAD + "class Scene_1(VnScene):\n    def other(self):\n        pass\n", "Scene_1")
    assert "AST-07" in rules(r) and "construct" in r.evidence()


@pytest.mark.parametrize("stmt", ["T = 8", "self.target_duration = 5", "self.T = 3", "target_duration = 2", "del self.target_duration"])
def test_ast07_cannot_set_duration(stmt):
    r = check_code(body(stmt), "Scene_1")
    assert "AST-07" in rules(r), (stmt, r.evidence())


def test_reading_T_attribute_like_numpy_transpose_is_allowed():
    assert check_code(body("m = np.eye(2).T", extra_head="import numpy as np\n"), "Scene_1").ok
    assert check_code(body("d = self.target_duration"), "Scene_1").ok


# ---- AST-08 cấu trúc cấm ----
@pytest.mark.parametrize("lines", [
    ["try:", "    pass", "except Exception:", "    pass"],
    ["while True:", "    pass"],
    ["with open_x() as f:", "    pass"],
    ["global g"],
    ["yield 1"],
])
def test_ast08_forbidden_statements(lines):
    r = check_code(body(*lines), "Scene_1")
    assert not r.ok and "AST-08" in rules(r), r.evidence()


def test_ast08_nonlocal_and_async():
    r = check_code(body("def f():", "    nonlocal q"), "Scene_1")
    assert "AST-08" in rules(r) or r.error_class == "SYNTAX_ERROR"
    src = HEAD + "class Scene_1(VnScene):\n    async def construct(self):\n        await x\n"
    assert "AST-08" in rules(check_code(src, "Scene_1"))


def test_lambda_and_for_are_allowed():
    assert check_code(body("m = always_redraw(lambda: Dot())", "for i in range(3):", "    self.add(Dot())"), "Scene_1").ok


# ---- AST-09 TeX ----
@pytest.mark.parametrize("tex", [
    r"\input{/etc/passwd}", r"\include{x}", r"\openin1=x", r"\openout1=x", r"\write18{ls}", r"\read1 to \x",
    r"\immediate\write16{x}", r"\catcode`\@=11", r"\usepackage{x}", r"\@input{x}", r"\InputIfFileExists{a}{b}{c}",
    r"\csname in\endcsname", r"\scantokens{x}", r"\special{x}", r"^^5cinput{x}", r"\includegraphics{x}",
    r"\RequirePackage{x}", r"\documentclass{x}", r"\verbatiminput{x}", r"\closein1", r"\detokenize{x}",
])
def test_tex_violations_detects(tex):
    assert tex_violations(tex), tex


@pytest.mark.parametrize("tex", [
    r"\int_0^3 x^2\,dx=9", r"\frac{a}{b}+\sqrt{c}", r"\vec{u}=(2,1)", r"a^2+b^2=c^2", r"\sum_{k=1}^{n} k",
    r"\begin{cases} x \\ y \end{cases}", r"\text{diện tích}", r"\left(\frac{1}{2}\right)^{n}", r"\alpha\beta\pi",
    r"x^{2}", r"\cdot \times \div \leq \geq \neq", r"\overline{AB}", r"\widehat{ABC}", r"\triangle ABC",
])
def test_tex_violations_clean_math_passes(tex):
    assert tex_violations(tex) == [], tex


def test_ast09_in_python_strings_and_folded_concatenation():
    assert "AST-09" in rules(check_code(body(r'x = MathTex(r"\input{a}")'), "Scene_1"))
    assert "AST-09" in rules(check_code(body(r'x = MathTex("\\in" + "put{a}")'), "Scene_1"))
    assert "AST-09" in rules(check_code(body(r'x = MathTex(f"\\input{{{1}}}")'), "Scene_1"))
    # mã sinh ra chứa "\\openout1=x" (hai dấu gạch chéo ngược, giá trị chuỗi là \openout1=x); viết "\o" đơn sẽ
    # gây DeprecationWarning "invalid escape sequence" ở ast.parse
    assert "AST-09" in rules(check_code(body(r'x = self.vn("\\openout1=x")'), "Scene_1"))   # mọi hằng chuỗi, không chỉ Tex
    assert check_code(body(r'x = MathTex(r"\frac{1}{2}", rf"x={3}")'), "Scene_1").ok


def test_check_strings_for_tex_walks_nested_params():
    assert check_strings_for_tex({"a": 1, "b": ["ok", {"c": r"\input{x}"}]})
    assert check_strings_for_tex({r"\openin": 1})                    # khóa dict cũng bị kiểm
    assert check_strings_for_tex(["x", ("y", "^^5c")])
    assert check_strings_for_tex({"a": [1, 2.5, True, None, "y=x^2", r"\frac{1}{2}"]}) == []
    deep = cur = []
    for _ in range(10):
        nxt = []
        cur.append(nxt)
        cur = nxt
    assert any("quá sâu" in m for m in check_strings_for_tex(deep))
    many = {"k": ["s"] * 600}
    assert any("quá nhiều chuỗi" in m for m in check_strings_for_tex(many))


def test_check_result_evidence_is_truncated_and_ordered():
    src = body(*["open('x')"] * 30)
    r = check_code(src, "Scene_1")
    assert len(r.violations) >= 1 and "dòng" in r.evidence()
    lines = [v.line for v in r.violations]
    assert lines == sorted(lines)


def test_s1_sympy_never_allowed_in_freeform_code():
    assert "sympy" not in sandbox.ALLOWED_IMPORT_ROOTS
    for stmt in ("import sympy", "from sympy import sympify", "import sympy as sp"):
        assert "AST-01" in rules(check_code(body("pass", extra_head=stmt + "\n"), "Scene_1"))


def test_limits_come_from_config():
    assert cfg.SANDBOX_MAX_CODE_LINES == 250 and cfg.SANDBOX_MAX_CODE_BYTES == 12 * 1024
