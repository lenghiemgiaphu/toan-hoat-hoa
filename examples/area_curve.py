"""Video 2: diện tích dưới đường cong y = x^2 trên [0, 3] (5 cảnh)."""
from __future__ import annotations

from manim import DOWN, LEFT, ORIGIN, Create, FadeIn, FadeOut, MathTex, VGroup, Write

from pipeline import config as cfg
from pipeline.scene_lib.base import VnScene, place_right
from pipeline.scene_lib.templates.area_under_curve import (
    make_area,
    make_axes_graph,
    make_rectangles,
    riemann_sum,
    tex_decimal,
)

TITLE = "Diện tích dưới đường cong"
A, B = 0.0, 3.0


def f(x: float) -> float:
    return x ** 2


def _ag():
    return make_axes_graph(f, "y=x^2", x_max=4, y_max=10, x_plot_end=3.1)


class AreaCurveS1(VnScene):
    def construct(self):
        self.title(TITLE)
        eq = MathTex(r"y=x^2", font_size=84, color=cfg.COLOR_GRAPH).move_to(ORIGIN)
        sub = self.vn("Diện tích phía dưới đường cong, từ 0 đến 3")
        sub.next_to(eq, DOWN, buff=0.7)
        self.play(Write(eq), run_time=1.5)
        self.checkpoint(self.at(0.5), "sub")
        self.play(FadeIn(sub), run_time=1.0)
        self.end_at()


class AreaCurveS2(VnScene):
    def construct(self):
        self.title(TITLE, animate=False)
        ag = _ag()
        note = VGroup(self.vn("Vùng cần tính diện tích"), self.vn("nằm giữa đường cong và trục hoành")).arrange(DOWN, buff=0.3)
        place_right(note)
        self.play(Create(ag.axes), run_time=1.2)
        self.play(Create(ag.graph), FadeIn(ag.label), run_time=1.5)
        self.checkpoint(self.at(0.6), "area")
        self.play(FadeIn(make_area(ag, A, B, 0.35)), FadeIn(note), run_time=1.2)
        self.end_at()


class AreaCurveS3(VnScene):
    def construct(self):
        self.title(TITLE, animate=False)
        ag = _ag()
        self.add(ag.axes, ag.graph, ag.label)
        prev_r, prev_s = None, None
        marks = (0.2, 0.55, 0.8)
        for n, mark in zip((6, 12, 24), marks):
            self.checkpoint(self.at(mark), f"n={n}")
            rects = make_rectangles(ag, f, A, B, n)
            s_tex = MathTex(rf"S_{{{n}}}\approx {tex_decimal(riemann_sum(f, A, B, n))}", font_size=cfg.MATH_FONT_SIZE)
            place_right(s_tex, fy=0.55)
            anims = [FadeIn(rects), Write(s_tex)]
            if prev_r is not None:
                anims += [FadeOut(prev_r), FadeOut(prev_s)]
            self.play(*anims, run_time=1.0)
            prev_r, prev_s = rects, s_tex
        self.end_at()


class AreaCurveS4(VnScene):
    def construct(self):
        self.title(TITLE, animate=False)
        ag = _ag()
        self.add(ag.axes, ag.graph, ag.label)
        rects = make_rectangles(ag, f, A, B, 24)
        self.add(rects)
        integral = MathTex(r"\int_0^3 x^2\,dx", font_size=cfg.MATH_FONT_SIZE + 12, color=cfg.COLOR_C)
        word = self.vn("Tích phân")
        grp = VGroup(word, integral).arrange(DOWN, buff=0.6)
        place_right(grp)
        self.play(FadeOut(rects), FadeIn(make_area(ag, A, B)), run_time=1.5)
        self.checkpoint(self.at(0.5), "integral")
        self.play(FadeIn(word), Write(integral), run_time=1.5)
        self.end_at()


class AreaCurveS5(VnScene):
    def construct(self):
        self.title(TITLE, animate=False)
        ag = _ag()
        self.add(ag.axes, ag.graph, ag.label, make_area(ag, A, B))
        fs = cfg.MATH_FONT_SIZE
        lines = VGroup(
            MathTex(r"\int_0^3 x^2\,dx", font_size=fs),
            MathTex(r"=\frac{3^3}{3}", font_size=fs),
            MathTex(r"=\frac{27}{3}=9", font_size=fs, color=cfg.COLOR_C),
        ).arrange(DOWN, buff=0.45, aligned_edge=LEFT)
        end = self.vn("Diện tích là 9 đơn vị vuông", color=cfg.COLOR_C)
        grp = VGroup(lines, end).arrange(DOWN, buff=0.7)
        place_right(grp)
        self.play(Write(lines[0]), run_time=1.0)
        self.checkpoint(self.at(0.3), "l2")
        self.play(Write(lines[1]), run_time=1.0)
        self.checkpoint(self.at(0.5), "l3")
        self.play(Write(lines[2]), run_time=1.0)
        self.checkpoint(self.at(0.75), "end_text")
        self.play(FadeIn(end), run_time=0.8)
        self.end_at()
