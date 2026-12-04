"""GraphFunction: vẽ đồ thị một hàm số và đánh dấu vài điểm kèm bảng giá trị.

Signature:
    GraphFunction(expr="x^2-1", x_range=(-3, 3), y_range=(-2, 8), points=(-2, 0, 2), duration=8.0)

usage_rules:
    - expr là CHUỖI biểu thức theo biến x, ví dụ "x^2-1", "sqrt(x)", "2*sin(x)", "1/(x+4)"; chỉ dùng số, x, + - * / ^, ngoặc tròn, các hàm sin cos tan sqrt exp ln abs và hằng pi, e; phép nhân phải viết dấu * (không viết "2x"); không dùng ** hay dấu phẩy.
    - Hàm phải hữu hạn và nằm trong y_range với mọi x trong x_range (kiểm trước khi render; vi phạm thì cảnh bị từ chối).
    - Nhãn công thức và bảng giá trị tự sinh từ expr; không có tham số công thức riêng.
    - points là các hoành độ cần đánh dấu, tối đa 4, mỗi điểm nằm trong x_range; bảng giá trị hiện ở nửa phải.
    - Số bước chia trục tự chọn là 1 (x) và 2 (y); không dùng cho x_range hay y_range rộng hơn 20 đơn vị.
"""
from __future__ import annotations

from manim import DOWN, LEFT, Axes, Create, Dot, FadeIn, MathTex, VGroup, Write

from pipeline import config as cfg
from pipeline.scene_lib.base import VnScene, place_right
from pipeline.scene_lib.curve_params import check_graph_params
from pipeline.scene_lib.geometry import region_center, region_size


def _fmt(x: float) -> str:
    return f"{x:g}"


class GraphFunction(VnScene):
    def __init__(self, expr: str = "x^2-1", x_range=(-3, 3), y_range=(-2, 8), points=(-2, 0, 2), **kwargs):
        # ADR-029: expr là chuỗi, được kiểm và biên dịch bằng bộ đánh giá an toàn TRƯỚC khi dựng cảnh.
        spec = check_graph_params(expr, x_range, y_range, points)
        kwargs.setdefault("duration", 8.0)
        super().__init__(**kwargs)
        self.spec = spec
        self.func = spec.func
        self.expr_tex = spec.expr_tex                       # cùng một cây AST với hàm được vẽ
        self.x_range, self.y_range, self.points = spec.x_range, spec.y_range, spec.points
        self.values = spec.values                           # y tại các điểm, tính bằng chính hàm đó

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
        for p, y in zip(self.points, self.values):
            dots.append(Dot(axes.c2p(p, y), color=cfg.COLOR_C))
            rows.add(MathTex(rf"x={_fmt(p)}\Rightarrow y={_fmt(round(y, 4) + 0.0)}", font_size=cfg.MATH_FONT_SIZE - 6))
        rows.arrange(DOWN, buff=0.4, aligned_edge=LEFT)
        place_right(rows)
        for dot, row in zip(dots, rows):
            self.play(FadeIn(dot), Write(row), run_time=0.8)
        self.end_at()
