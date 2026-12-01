"""Thư viện cảnh. Import gói này KHÔNG import manim: phần thuần Python vẫn dùng được khi thiếu Manim.

`from scene_lib import *` là cách code do LLM sinh lấy VnScene và các hàm đặt vị trí (CODEGEN luật 1).
`__all__` (S1, ESC-G2-1) chỉ liệt kê tên an toàn: không xuất os, sys, sympy hay mô-đun hệ thống nào.
VnScene và các hàm đặt vị trí nạp lười (PEP 562) vì scene_lib.base cần Manim.
Các lớp mẫu cảnh KHÔNG xuất ở đây: đường mẫu đi qua factory trong sandbox (Q7), không qua code LLM.
"""
from pipeline import config as _cfg

LEFT_REGION = _cfg.LEFT_REGION
RIGHT_REGION = _cfg.RIGHT_REGION
FULL_REGION = _cfg.FULL_REGION
COLOR_TEXT = _cfg.COLOR_TEXT
COLOR_A = _cfg.COLOR_A
COLOR_B = _cfg.COLOR_B
COLOR_C = _cfg.COLOR_C
COLOR_ACCENT = _cfg.COLOR_ACCENT
COLOR_AXIS = _cfg.COLOR_AXIS

_LAZY_FROM_BASE = ("VnScene", "fit_in", "place_in", "place_left", "place_right", "overflow_of")

__all__ = [
    *_LAZY_FROM_BASE,
    "LEFT_REGION", "RIGHT_REGION", "FULL_REGION",
    "COLOR_TEXT", "COLOR_A", "COLOR_B", "COLOR_C", "COLOR_ACCENT", "COLOR_AXIS",
]


def __getattr__(name):
    if name in _LAZY_FROM_BASE:
        from pipeline.scene_lib import base
        return getattr(base, name)
    raise AttributeError(f"module 'scene_lib' không có thuộc tính {name!r}")
