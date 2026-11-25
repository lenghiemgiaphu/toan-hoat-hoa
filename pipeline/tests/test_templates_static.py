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
