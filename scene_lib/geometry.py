"""Hình học vùng thuần Python (không cần manim)."""
from __future__ import annotations

from pipeline import config as cfg


def region_size(region):
    x0, x1, y0, y1 = region
    return x1 - x0, y1 - y0


def region_center(region):
    x0, x1, y0, y1 = region
    return (x0 + x1) / 2.0, (y0 + y1) / 2.0


def shrink_factor(width: float, height: float, region, *, max_scale: float = 1.0) -> float:
    """Hệ số scale để (width x height) vừa vùng; chỉ thu nhỏ trừ khi max_scale > 1."""
    rw, rh = region_size(region)
    if width <= 0 or height <= 0:
        return 1.0
    return min(max_scale, rw / width, rh / height)


def overflow_of_box(left: float, right: float, bottom: float, top: float) -> float:
    """Độ vượt (đơn vị Manim) ra khỏi vùng an toàn; 0 nếu nằm trong."""
    return max(
        0.0,
        -cfg.SAFE_X - left,
        right - cfg.SAFE_X,
        -cfg.SAFE_Y - bottom,
        top - cfg.SAFE_Y,
    )


def clamp_center(cx, cy, w, h, region):
    x0, x1, y0, y1 = region
    cx = min(max(cx, x0 + w / 2), x1 - w / 2)
    cy = min(max(cy, y0 + h / 2), y1 - h / 2)
    return cx, cy
