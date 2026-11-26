"""Kiểm tra tĩnh (AST, không cần Manim): mỗi mẫu có docstring Signature + usage_rules."""
import ast
from pathlib import Path

import pytest

from pipeline.scene_lib.docparse import parse_template_doc

TPL_DIR = Path(__file__).resolve().parents[1] / "scene_lib" / "templates"
EXPECTED = {
    "area_under_curve.py": "AreaUnderCurve",
    "pythagoras.py": "PythagorasProof",
    "vector_add.py": "VectorAdd",
    "graph_function.py": "GraphFunction",
}


@pytest.mark.parametrize("fname,cls", sorted(EXPECTED.items()))
def test_template_docstring_has_signature_and_rules(fname, cls):
    tree = ast.parse((TPL_DIR / fname).read_text(encoding="utf-8"))
    mod_doc = ast.get_docstring(tree)
    assert any(isinstance(n, ast.ClassDef) and n.name == cls for n in tree.body)
    parsed = parse_template_doc(mod_doc)
    assert parsed["signature"].startswith(cls + "("), parsed
    assert len(parsed["usage_rules"]) >= 3
    assert parsed["summary"]


def test_parse_template_doc_basic():
    doc = "Tóm tắt.\n\nSignature:\n    Foo(a=1)\n\nusage_rules:\n    - Một\n    - Hai\n"
    p = parse_template_doc(doc)
    assert p == {"summary": "Tóm tắt.", "signature": "Foo(a=1)", "usage_rules": ["Một", "Hai"]}


PKG = Path(__file__).resolve().parents[1]
SCENE_FILES = (sorted((PKG / "scene_lib" / "templates").glob("[a-z]*.py"))
               + [PKG / "examples" / f for f in ("pythagoras.py", "area_curve.py", "vector_add.py")]
               + [PKG / "smoke.py"])


def _scene_classes(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for n in tree.body:
        if isinstance(n, ast.ClassDef) and any(getattr(b, "id", None) == "VnScene" for b in n.bases):
            yield n


def test_every_scene_class_is_found():
    names = [c.name for f in SCENE_FILES for c in _scene_classes(f)]
    assert len(names) >= 4 + 15 + 1, names  # 4 mẫu + 15 cảnh ví dụ + SmokeScene


@pytest.mark.parametrize("path", [f for f in SCENE_FILES if f.name != "__init__.py"], ids=lambda p: p.name)
def test_scene_classes_accept_duration_kwarg(path):
    """Mọi cảnh phải tạo được bằng cls(duration=T): hoặc dùng __init__ của VnScene, hoặc có **kwargs
    và chuyển tiếp **kwargs cho super().__init__."""
    for cls in _scene_classes(path):
        init = next((n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "__init__"), None)
        if init is None:
            continue
        assert init.args.kwarg is not None, f"{cls.name}.__init__ thiếu **kwargs"
        src = ast.get_source_segment(path.read_text(encoding="utf-8"), init)
        assert "super().__init__(" in src and "**kwargs" in src.split("super().__init__(", 1)[1], cls.name


def test_checkpoint_signature_has_optional_t_adr014():
    tree = ast.parse((PKG / "scene_lib" / "base.py").read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "checkpoint")
    names = [a.arg for a in fn.args.args]
    assert names[:3] == ["self", "t", "label"]
    assert len(fn.args.defaults) == 2 and all(isinstance(d, ast.Constant) and d.value is None for d in fn.args.defaults)
