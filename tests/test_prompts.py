"""Prompt v1, schema, catalog mẫu, scene_lib.__all__ (ESC-G2-1, S1). Thuần Python, không cần Manim."""
import ast
import copy
import json
from pathlib import Path

import pytest

from pipeline import config as cfg
from pipeline import prompts
from pipeline.scene_lib import catalog

PKG = Path(__file__).resolve().parents[1]
V1 = PKG / "prompts" / "v1"


def test_version_file_and_files_exist():
    assert (PKG / "prompts" / "VERSION").read_text(encoding="utf-8").strip() == "v1" == prompts.latest_version()
    for n in prompts.SYSTEM_NAMES:
        assert (V1 / f"{n}.md").read_text(encoding="utf-8").strip(), n
    for n in prompts.SCHEMA_NAMES:
        assert isinstance(prompts.load_schema(n), dict), n


@pytest.mark.parametrize("bad", ["../v1", "v1/../../x", "1", "V1", "v", "v1 ", ""])
def test_version_rejects_path_traversal(bad):
    with pytest.raises(ValueError):
        prompts.prompt_version(bad or "x")


def test_planner_prompt_has_dieu_phoi_edits():
    t = prompts.load_system("planner.system")
    assert "kiêm" in t and "kêm" not in t                       # sửa lỗi chính tả của Điều phối
    assert "tổng 150–165 từ" in t and "tổng không quá 170" not in t   # ADR-020
    assert "mỗi cảnh 25–45 từ" in t
    assert "<de_bai>" in t and "submit_script" in t             # chống prompt injection, tên công cụ
    assert "{grade_level}" in t and "{templates}" in t


def test_codegen_prompt_has_dieu_phoi_edits_and_s1():
    t = prompts.load_system("codegen.system")
    rule1 = next(l for l in t.splitlines() if l.startswith("1. "))
    assert "from manim import *" in rule1 and "from scene_lib import *" in rule1
    assert "Cấm: sympy" in rule1 and "import: from manim import *, from scene_lib import *, numpy, math." in rule1  # S1
    assert "KHÔNG tự đặt T" in t and "cls(duration=T)" in t and "self.target_duration" in t
    assert "Scene_{N}" in t and "{class_name}" in t                        # Q1
    assert "self.checkpoint(self.at(0.5))" in t and "chỉ kiểm bố cục, không chờ" in t
    assert "self.vn(text, size=...)" in t and "self.title(text)" in t
    assert "place_left, place_right, fit_in" in t
    assert "T chỉ là thông tin ngữ cảnh" in t


def test_repair_prompt_forbids_sympy_and_covers_ast_classes():
    t = prompts.load_system("repair.system")
    assert "sympy" in t and "AST_VIOLATION" in t and "SYNTAX_ERROR" in t and "confidence = low" in t


def test_render_planner_and_codegen():
    cat = catalog.load_catalog()
    out = prompts.render_planner_system("10-12", catalog.format_for_prompt(cat))
    assert "lớp 10-12" in out and "{grade_level}" not in out and "{templates}" not in out
    for t in cat:
        assert t["id"] in out
    with pytest.raises(ValueError):
        prompts.render_planner_system("lớp 11", "x")
    c = prompts.render_codegen_system("Scene_3")
    assert "{class_name}" not in c and "Scene_3" in c and "Scene_{N}" in c
    with pytest.raises(ValueError):
        prompts.render_codegen_system("Scene_9")
    assert prompts.class_name_for("scene_4") == "Scene_4"
    with pytest.raises(ValueError):
        prompts.class_name_for("scene_0")


def test_catalog_lists_four_g1_templates_by_class_name():
    ids = [t["id"] for t in catalog.load_catalog()]
    assert ids == sorted(["AreaUnderCurve", "GraphFunction", "PythagorasProof", "VectorAdd"])
    for t in catalog.load_catalog():
        assert t["signature"].startswith(t["id"] + "(") and len(t["usage_rules"]) >= 3


def test_planner_schema_matches_esc_g2_1_section_a():
    s = prompts.load_schema("planner")
    assert s["required"] == ["title", "grade_level", "refusal", "scenes"] and s["additionalProperties"] is False
    assert s["properties"]["scenes"]["maxItems"] == cfg.SCRIPT_MAX_SCENES
    scene = s["$defs"]["Scene"]
    assert scene["properties"]["on_screen"]["maxItems"] == 8          # khớp CODEGEN luật 5
    assert scene["properties"]["id"]["pattern"] == "^scene_[1-5]$"
    assert "$schema" not in s                                         # không ép Draft cho tool use
    for banned in ("oneOf", "anyOf", "if", "then", "else", "allOf"):  # chỉ từ khóa cơ bản
        assert banned not in json.dumps(s)


def test_inline_refs_removes_refs_and_keeps_structure():
    s = prompts.load_schema("planner")
    flat = prompts.inline_refs(s)
    txt = json.dumps(flat)
    assert "$ref" not in txt and "$defs" not in txt
    item = flat["properties"]["scenes"]["items"]
    assert item["required"][0] == "id" and "claims" in item["properties"]
    assert item["properties"]["claims"]["items"]["required"] == ["statement", "check"]
    assert "$defs" in s                                               # bản gốc không bị sửa


def test_inline_refs_rejects_recursive_ref():
    s = {"type": "object", "properties": {"a": {"$ref": "#/$defs/A"}},
         "$defs": {"A": {"type": "object", "properties": {"b": {"$ref": "#/$defs/A"}}}}}
    with pytest.raises(ValueError):
        prompts.inline_refs(s)


GOOD_SCRIPT = {
    "title": "Pythagoras", "grade_level": "10-12", "refusal": None,
    "scenes": [{"id": f"scene_{i}", "goal": "g", "template": None, "params": {},
                "narration_spoken": "Đây là một câu lời thoại đủ dài để qua giới hạn tối thiểu.",
                "on_screen": [{"kind": "math", "content": "a^2+b^2=c^2"}],
                "claims": [{"statement": "9+16=25", "check": {"type": "numeric", "lhs": "9+16", "rhs": "25", "tolerance": 1e-9}}]}
               for i in range(1, 5)],
}


def test_schema_validates_good_and_rejects_bad_when_jsonschema_available():
    js = pytest.importorskip("jsonschema")
    schema = prompts.load_schema("planner")
    validator = js.validators.validator_for(schema, default=js.Draft202012Validator)
    validator.check_schema(schema)
    v = validator(schema)
    assert not list(v.iter_errors(GOOD_SCRIPT))
    bad = copy.deepcopy(GOOD_SCRIPT)
    bad["scenes"][0]["id"] = "scene_9"
    bad["scenes"][1]["on_screen"][0]["kind"] = "image"
    bad["extra"] = 1
    assert len(list(v.iter_errors(bad))) >= 3
    # bản inline cũng hợp lệ và chấp nhận cùng dữ liệu tốt
    flat = prompts.inline_refs(schema)
    assert not list(validator(flat).iter_errors(GOOD_SCRIPT))


def test_scene_lib_all_exports_only_safe_names_s1():
    tree = ast.parse((PKG / "scene_lib" / "__init__.py").read_text(encoding="utf-8"))
    imported = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    assert not ({"os", "sys", "sympy", "subprocess"} & imported), imported
    import pipeline.scene_lib as sl
    assert {"VnScene", "place_left", "place_right", "fit_in"} <= set(sl.__all__)
    assert not ({"os", "sys", "sympy", "np", "numpy", "math"} & set(sl.__all__))
    for banned in ("AreaUnderCurve", "PythagorasProof", "VectorAdd", "GraphFunction"):
        assert banned not in sl.__all__
    assert sl.COLOR_A == cfg.COLOR_A and sl.LEFT_REGION == cfg.LEFT_REGION
    with pytest.raises(AttributeError):
        sl.khong_co


@pytest.mark.manim
def test_scene_lib_star_import_gives_vnscene():
    pytest.importorskip("manim")
    ns = {}
    exec("from pipeline.scene_lib import *", ns)
    assert ns["VnScene"].__name__ == "VnScene" and "os" not in ns and "sympy" not in ns
