"""Registry 3 video mẫu. Dữ liệu (scripts) thuần Python; lớp cảnh chỉ nạp khi cần (cần Manim)."""
from __future__ import annotations

from importlib import import_module

from pipeline.examples.scripts import EXAMPLES, ExampleSpec


def names() -> list[str]:
    return sorted(EXAMPLES)


def get_spec(name: str) -> ExampleSpec:
    key = name.replace("-", "_")
    if key not in EXAMPLES:
        raise KeyError(f"Không có ví dụ {name!r}. Có: {', '.join(names())}")
    return EXAMPLES[key]


def load_scene_classes(name: str) -> list[type]:
    spec = get_spec(name)
    mod = import_module(f"pipeline.examples.{spec.module}")
    return [getattr(mod, s.scene_class) for s in spec.scenes]
