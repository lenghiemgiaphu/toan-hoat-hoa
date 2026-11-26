"""Video 3: cộng vector u=(2,1) và v=(1,3) (5 cảnh)."""
from __future__ import annotations

from manim import DOWN, DR, UL, Arrow, Create, FadeIn, MathTex, VGroup, Write

from pipeline import config as cfg
from pipeline.scene_lib.base import VnScene, place_right
from pipeline.scene_lib.templates.vector_add import algebra_lines, make_vector_plane, vec_label

TITLE = "Cộng hai vector"
U, V = (2, 1), (1, 3)
S = (U[0] + V[0], U[1] + V[1])


class VectorAddS1(VnScene):
    def construct(self):
        self.title(TITLE)
        arrow = Arrow([-2.5, -0.8, 0], [2.5, 1.2, 0], buff=0, color=cfg.COLOR_A, stroke_width=8)
        word = self.vn("Vector", size=44, weight="BOLD").next_to(arrow, UL, buff=0.1)
        sub = self.vn("Có độ lớn và có hướng").next_to(arrow, DOWN, buff=0.9)
        self.play(Create(arrow), run_time=1.5)
        self.checkpoint(self.at(0.3), "word")
        self.play(FadeIn(word), run_time=0.8)
        self.checkpoint(self.at(0.55), "sub")
        self.play(FadeIn(sub), run_time=0.8)
        self.end_at()


class VectorAddS2(VnScene):
    def construct(self):
        self.title(TITLE, animate=False)
        vp = make_vector_plane(U, V)
        self.add(vp.axes)
        au = vp.arrow((0, 0), U, cfg.COLOR_A)
        av = vp.arrow((0, 0), V, cfg.COLOR_B)
        lu = vec_label(r"\vec{u}", cfg.COLOR_A).next_to(au.get_center(), DR, buff=0.1)
        lv = vec_label(r"\vec{v}", cfg.COLOR_B).next_to(av.get_center(), UL, buff=0.1)
        fs = cfg.MATH_FONT_SIZE
        coords = VGroup(
            MathTex(r"\vec{u}=(2,1)", font_size=fs, color=cfg.COLOR_A),
            MathTex(r"\vec{v}=(1,3)", font_size=fs, color=cfg.COLOR_B),
        ).arrange(DOWN, buff=0.6)
        place_right(coords)
        self.play(Create(au), FadeIn(lu), Write(coords[0]), run_time=1.5)
        self.checkpoint(self.at(0.5), "v")
        self.play(Create(av), FadeIn(lv), Write(coords[1]), run_time=1.5)
        self.end_at()


class VectorAddS3(VnScene):
    def construct(self):
        self.title(TITLE, animate=False)
        vp = make_vector_plane(U, V)
        au = vp.arrow((0, 0), U, cfg.COLOR_A)
        av = vp.arrow((0, 0), V, cfg.COLOR_B).set_opacity(0.4)
        lu = vec_label(r"\vec{u}", cfg.COLOR_A).next_to(au.get_center(), DR, buff=0.1)
        self.add(vp.axes, au, lu, av)
        av2 = vp.arrow(U, S, cfg.COLOR_B)
        asum = vp.arrow((0, 0), S, cfg.COLOR_C)
        lsum = vec_label(r"\vec{u}+\vec{v}", cfg.COLOR_C).next_to(asum.get_center(), UL, buff=0.2)
        notes = VGroup(
            self.vn("Đặt điểm đầu của v vào điểm cuối của u"),
            self.vn("Tổng: mũi tên từ gốc đến điểm cuối của v", color=cfg.COLOR_C),
        ).arrange(DOWN, buff=0.6)
        place_right(notes)
        self.play(Create(av2), FadeIn(notes[0]), run_time=1.5)
        self.checkpoint(self.at(0.55), "sum")
        self.play(Create(asum), FadeIn(lsum), FadeIn(notes[1]), run_time=1.5)
        self.end_at()


class VectorAddS4(VnScene):
    def construct(self):
        self.title(TITLE, animate=False)
        vp = make_vector_plane(U, V)
        au = vp.arrow((0, 0), U, cfg.COLOR_A)
        av2 = vp.arrow(U, S, cfg.COLOR_B)
        asum = vp.arrow((0, 0), S, cfg.COLOR_C)
        self.add(vp.axes, au, av2, asum)
        lines = algebra_lines(U, V)
        place_right(lines)
        for i, line in enumerate(lines):
            self.checkpoint(self.at(0.1 + 0.2 * i), f"eq{i}")
            self.play(Write(line), run_time=0.8)
        self.end_at()


class VectorAddS5(VnScene):
    def construct(self):
        self.title(TITLE, animate=False)
        vp = make_vector_plane(U, V)
        au = vp.arrow((0, 0), U, cfg.COLOR_A)
        av = vp.arrow((0, 0), V, cfg.COLOR_B)
        asum = vp.arrow((0, 0), S, cfg.COLOR_C)
        av2 = vp.arrow(U, S, cfg.COLOR_B).set_opacity(0.6)
        au2 = vp.arrow(V, S, cfg.COLOR_A).set_opacity(0.6)
        self.add(vp.axes, au, av, asum, av2)
        eq = MathTex(r"\vec{u}+\vec{v}=\vec{v}+\vec{u}", font_size=cfg.MATH_FONT_SIZE + 4, color=cfg.COLOR_C)
        word = self.vn("Phép cộng có tính giao hoán")
        grp = VGroup(eq, word).arrange(DOWN, buff=0.7)
        place_right(grp)
        self.play(Create(au2), run_time=1.5)
        self.checkpoint(self.at(0.5), "eq")
        self.play(Write(eq), run_time=1.5)
        self.checkpoint(self.at(0.75), "word")
        self.play(FadeIn(word), run_time=1.0)
        self.end_at()
