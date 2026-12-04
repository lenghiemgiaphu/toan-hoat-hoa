"""AreaUnderCurve: diện tích dưới đường cong bằng tổng các hình chữ nhật mỏng rồi tích phân.

Signature:
    AreaUnderCurve(expr="x^2", a=0.0, b=3.0, x_max=4.0, y_max=10.0, x_plot_end=3.1,
                   ns=(6, 12, 24), duration=12.0)

usage_rules:
    - expr là CHUỖI biểu thức theo biến x, ví dụ "x^2", "sqrt(x)+1", "0.5*x+1", "2*sin(x)+3"; chỉ dùng số, x, + - * / ^, ngoặc tròn, các hàm sin cos tan sqrt exp ln abs và hằng pi, e; phép nhân phải viết dấu * (không viết "2x"); không dùng ** hay dấu phẩy.
    - Hàm phải hữu hạn và nằm trong [0, y_max] với mọi x trong [0, x_plot_end]; cần 0 <= a < b <= x_plot_end <= x_max (các số tối đa 20).
    - Công thức hiện trên màn hình (nhãn đồ thị, tích phân) tự sinh từ expr; không có tham số công thức riêng. Giá trị sau dấu xấp xỉ là số tính bằng số, làm tròn hai chữ số thập phân.
    - Đồ thị nằm nửa trái (trục bắt đầu từ 0); tổng hình chữ nhật S_n và kết quả tích phân ở nửa phải.
    - ns tối đa 3 giá trị nguyên tăng dần, mỗi n <= 40 để render nhanh.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from manim import Axes, Create, FadeIn, FadeOut, MathTex, Write

from pipeline import config as cfg
from pipeline.scene_lib.base import VnScene, place_right
from pipeline.scene_lib.curve_params import check_area_params
from pipeline.scene_lib.geometry import region_center, region_size


def tex_decimal(x: float, nd: int = 2) -> str:
    """Số thập phân cho TeX, dùng dấu phẩy: 6{,}88."""
    return f"{x:.{nd}f}".replace(".", "{,}")


@dataclass
class AxesGraph:
    axes: Axes
    graph: object
    label: MathTex


def make_axes_graph(func: Callable[[float], float], expr_tex: str, x_max: float, y_max: float,
                    x_plot_end: float, x_step: float = 1, y_step: float = 2,
                    label_xy=None, region=cfg.LEFT_REGION) -> AxesGraph:
    rw, rh = region_size(region)
    axes = Axes(
        x_range=[0, x_max, x_step], y_range=[0, y_max, y_step],
        x_length=rw * 0.85, y_length=rh * 0.80, tips=False,
        axis_config={"include_numbers": True, "font_size": 22, "color": cfg.COLOR_AXIS},
    )
    cx, cy = region_center(region)
    axes.move_to([cx, cy, 0])
    graph = axes.plot(func, x_range=[0, x_plot_end], color=cfg.COLOR_GRAPH)
    lx, ly = label_xy or (x_max * 0.3, y_max * 0.85)
    label = MathTex(expr_tex, font_size=cfg.LABEL_FONT_SIZE + 8, color=cfg.COLOR_GRAPH).move_to(axes.c2p(lx, ly))
    return AxesGraph(axes, graph, label)


def riemann_sum(func, a: float, b: float, n: int) -> float:
    dx = (b - a) / n
    return float(sum(func(a + i * dx) for i in range(n)) * dx)


def make_rectangles(ag: AxesGraph, func, a: float, b: float, n: int):
    return ag.axes.get_riemann_rectangles(
        ag.graph, x_range=[a, b], dx=(b - a) / n, input_sample_type="left",
        stroke_width=0.6, stroke_color=cfg.COLOR_TEXT, fill_opacity=0.55,
        color=(cfg.COLOR_A, cfg.COLOR_B),
    )


def make_area(ag: AxesGraph, a: float, b: float, opacity: float = 0.45):
    return ag.axes.get_area(ag.graph, x_range=(a, b), color=cfg.COLOR_AREA, opacity=opacity)


class AreaUnderCurve(VnScene):
    def __init__(self, expr: str = "x^2", a: float = 0.0, b: float = 3.0,
                 x_max: float = 4.0, y_max: float = 10.0, x_plot_end: float = 3.1,
                 ns=(6, 12, 24), **kwargs):
        # ADR-029: expr là chuỗi, được kiểm và biên dịch bằng bộ đánh giá an toàn TRƯỚC khi dựng cảnh.
        spec = check_area_params(expr, a, b, x_max, y_max, x_plot_end, ns)
        kwargs.setdefault("duration", 12.0)
        super().__init__(**kwargs)
        self.spec = spec
        self.func = spec.func
        self.expr_tex, self.exact_tex = spec.expr_tex, spec.integral_tex   # cùng một cây AST với hàm được vẽ
        self.a, self.b = spec.a, spec.b
        self.x_max, self.y_max, self.x_plot_end = spec.x_max, spec.y_max, spec.x_plot_end
        self.ns = spec.ns

    def construct(self):
        self.title("Diện tích dưới đường cong")
        ag = make_axes_graph(self.func, self.expr_tex, self.x_max, self.y_max, self.x_plot_end)
        self.play(Create(ag.axes), run_time=1.2)
        self.play(Create(ag.graph), FadeIn(ag.label), run_time=1.2)
        self.checkpoint(self.at(0.25), "rects")
        prev_rects, prev_sum = None, None
        for i, n in enumerate(self.ns):
            rects = make_rectangles(ag, self.func, self.a, self.b, n)
            s_tex = MathTex(rf"S_{{{n}}}\approx {tex_decimal(riemann_sum(self.func, self.a, self.b, n))}",
                            font_size=cfg.MATH_FONT_SIZE)
            place_right(s_tex, fy=0.6)
            anims = [FadeIn(rects), Write(s_tex)]
            if prev_rects is not None:
                anims += [FadeOut(prev_rects), FadeOut(prev_sum)]
            self.play(*anims, run_time=1.0)
            prev_rects, prev_sum = rects, s_tex
            self.checkpoint(self.at(0.25 + 0.15 * (i + 1)), f"n={n}")
        area = make_area(ag, self.a, self.b)
        exact = MathTex(self.exact_tex, font_size=cfg.MATH_FONT_SIZE, color=cfg.COLOR_C)
        place_right(exact, fy=0.3)
        self.play(FadeOut(prev_rects), FadeIn(area), Write(exact), run_time=1.5)
        self.end_at()
