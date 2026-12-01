"""Nạp prompt và schema theo phiên bản (ESC-G2-1 §A: pipeline/prompts/vN/). Thuần Python."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Optional

from pipeline import config as cfg

SYSTEM_NAMES = ("planner.system", "codegen.system", "repair.system")
SCHEMA_NAMES = ("planner", "codegen", "repair")
_VERSION_RE = re.compile(r"^v[0-9]+$")


def prompt_version(version: Optional[str] = None) -> str:
    v = version or cfg.PROMPT_VERSION
    if not _VERSION_RE.match(v):          # PROMPT_VERSION đến từ biến môi trường: chặn path traversal
        raise ValueError(f"PROMPT_VERSION không hợp lệ: {v!r} (cần dạng v1, v2...)")
    return v


def _dir(version: Optional[str]) -> Path:
    d = cfg.PROMPTS_DIR / prompt_version(version)
    if not d.is_dir():
        raise FileNotFoundError(f"Không có thư mục prompt {d}")
    return d


def latest_version() -> str:
    return (cfg.PROMPTS_DIR / "VERSION").read_text(encoding="utf-8").strip()


def load_system(name: str, version: Optional[str] = None) -> str:
    if name not in SYSTEM_NAMES:
        raise KeyError(f"Prompt {name!r} không tồn tại; có: {SYSTEM_NAMES}")
    return (_dir(version) / f"{name}.md").read_text(encoding="utf-8").rstrip("\n")


def load_schema(name: str, version: Optional[str] = None) -> dict:
    if name not in SCHEMA_NAMES:
        raise KeyError(f"Schema {name!r} không tồn tại; có: {SCHEMA_NAMES}")
    return json.loads((_dir(version) / f"{name}.schema.json").read_text(encoding="utf-8"))


def inline_refs(schema: dict) -> dict:
    """Bản sao KHÔNG còn $ref/$defs để gửi cho tool use (việc API nhận $ref hay không chưa kiểm chứng).
    File .schema.json vẫn là nguồn sự thật duy nhất (ADR-025) và dùng nguyên bản để kiểm bằng jsonschema."""
    defs = schema.get("$defs", {})

    def walk(node, stack=()):
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].rsplit("/", 1)[-1]
                if name in stack:
                    raise ValueError(f"$ref đệ quy: {name}")
                return walk(copy.deepcopy(defs[name]), stack + (name,))
            return {k: walk(v, stack) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [walk(v, stack) for v in node]
        return node

    return walk(schema)


def render_planner_system(grade_level: str, templates_text: str, version: Optional[str] = None) -> str:
    # replace thay vì str.format: prompt có thể chứa dấu ngoặc nhọn
    if grade_level not in ("8-9", "10-12", "advanced"):
        raise ValueError(f"grade_level không hợp lệ: {grade_level!r}")
    return (load_system("planner.system", version)
            .replace("{grade_level}", grade_level).replace("{templates}", templates_text))


def render_codegen_system(class_name: str, version: Optional[str] = None) -> str:
    if not re.fullmatch(r"Scene_[1-5]", class_name):
        raise ValueError(f"class_name phải dạng Scene_N (N=1..5), nhận {class_name!r}")
    return load_system("codegen.system", version).replace("{class_name}", class_name)


def class_name_for(scene_id: str) -> str:
    """scene_3 -> Scene_3 (Q1)."""
    m = re.fullmatch(r"scene_([1-5])", scene_id)
    if not m:
        raise ValueError(f"id cảnh không hợp lệ: {scene_id!r}")
    return f"Scene_{m.group(1)}"
