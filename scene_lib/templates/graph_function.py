"""GraphFunction: vẽ đồ thị một hàm số và đánh dấu vài điểm kèm bảng giá trị.

Signature:
    GraphFunction(func=lambda x: x**2 - 1, expr_tex="y=x^2-1", x_range=(-3, 3), y_range=(-2, 8),
                  points=(-2, 0, 2), duration=8.0)

usage_rules:
    - func xác định trên x_range và nằm trong y_range; expr_tex là toán thuần (MathTex).
    - points là các hoành độ cần đánh dấu, tối đa 4; bảng giá trị hiện ở nửa phải.
    - Số bước chia trục tự chọn là 1 (x) và 2 (y); không dùng cho x_range hay y_range rộng hơn 20 đơn vị.
"""
from __future__ import annotations

from manim import DOWN, LEFT, Axes, Create, Dot, FadeIn, MathTex, VGroup, Write

from pipeline import config as cfg
from pipeline.scene_lib.base import VnScene, place_right
from pipeline.scene_lib.geometry import region_center, region_size


def _fmt(x: float) -> str:
    return f"{x:g}"


class GraphFunction(VnScene):
    def __init__(self, func=None, expr_tex: str = "y=x^2-1", x_range=(-3, 3), y_range=(-2, 8),
                 points=(-2, 0, 2), **kwargs):
        kwargs.setdefault("duration", 8.0)
        super().__init__(**kwargs)
        self.func = func or (lambda x: x ** 2 - 1)
        self.expr_tex = expr_tex
        self.x_range, self.y_range, self.points = tuple(x_range), tuple(y_range), tuple(points)

    def construct(self):
        self.title("Đồ thị hàm số")
        rw, rh = region_size(cfg.LEFT_REGION)
        x0, x1 = self.x_range
        y0, y1 = self.y_range
        axes = Axes(
            x_range=[x0, x1, 1], y_range=[y0, y1, 2], x_length=rw * 0.85, y_length=rh * 0.80,
            tips=False, axis_config={"include_numbers": True, "font_size": 22, "color": cfg.COLOR_AXIS},
        )
        cx, cy = region_center(cfg.LEFT_REGION)
        axes.move_to([cx, cy, 0])
        graph = axes.plot(self.func, x_range=[x0, x1], color=cfg.COLOR_GRAPH)
        label = MathTex(self.expr_tex, font_size=cfg.LABEL_FONT_SIZE + 8, color=cfg.COLOR_GRAPH)
        label.move_to(axes.c2p(x0 + 0.28 * (x1 - x0), y1 - 0.1 * (y1 - y0)))
        self.play(Create(axes), run_time=1.2)
        self.play(Create(graph), FadeIn(label), run_time=1.5)
        self.checkpoint(self.at(0.4), "points")
        dots, rows = [], VGroup()
        for p in self.points:
            y = self.func(p)
            dots.append(Dot(axes.c2p(p, y), color=cfg.COLOR_C))
            rows.add(MathTex(rf"x={_fmt(p)}\Rightarrow y={_fmt(round(y, 4))}", font_size=cfg.MATH_FONT_SIZE - 6))
        rows.arrange(DOWN, buff=0.4, aligned_edge=LEFT)
        place_right(rows)
        for dot, row in zip(dots, rows):
            self.play(FadeIn(dot), Write(row), run_time=0.8)
        self.end_at()
