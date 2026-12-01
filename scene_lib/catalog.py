"""Danh mục mẫu cảnh đọc bằng AST, KHÔNG import Manim (planner và test chạy được khi thiếu Manim).

id của mẫu = tên lớp (khớp TEMPLATES_BY_NAME). Nguồn là docstring đầu module (Signature + usage_rules).
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

from pipeline.scene_lib.docparse import parse_template_doc

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_SIG_NAME = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\(")


def load_catalog(templates_dir: Path = TEMPLATES_DIR) -> list[dict]:
    """[{id, signature, summary, usage_rules, module}] sắp theo id."""
    out = []
    for path in sorted(Path(templates_dir).glob("[a-z]*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        doc = ast.get_docstring(tree)
        if not doc:
            continue
        info = parse_template_doc(doc)
        m = _SIG_NAME.match(info["signature"])
        if not m:
            raise ValueError(f"{path.name}: Signature phải bắt đầu bằng tên lớp, nhận {info['signature'][:40]!r}")
        cls = m.group(1)
        if not any(isinstance(n, ast.ClassDef) and n.name == cls for n in tree.body):
            raise ValueError(f"{path.name}: không thấy lớp {cls}")
        out.append({"id": cls, "module": path.stem, **info})
    ids = [t["id"] for t in out]
    if len(ids) != len(set(ids)):
        raise ValueError(f"id mẫu trùng nhau: {ids}")
    return sorted(out, key=lambda t: t["id"])


def format_for_prompt(catalog: list[dict]) -> str:
    """Khối chữ đưa vào <templates> của prompt PLANNER."""
    blocks = []
    for t in catalog:
        rules = "\n".join(f"    - {r}" for r in t["usage_rules"])
        blocks.append(f"id: {t['id']}\nmô tả: {t['summary']}\nchữ ký:\n    {t['signature']}\nusage_rules:\n{rules}")
    return "\n\n".join(blocks)
