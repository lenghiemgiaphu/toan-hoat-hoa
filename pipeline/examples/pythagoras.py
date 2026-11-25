"""Video 1: Pythagoras bằng hình học (5 cảnh). Lời thoại ở examples/scripts.py."""
from __future__ import annotations

from manim import DOWN, LEFT, ORIGIN, Create, FadeIn, MathTex, VGroup, Write

from pipeline import config as cfg
from pipeline.scene_lib.base import VnScene, place_right
from pipeline.scene_lib.templates.pythagoras import build_pythagoras_figure

TITLE = "Định lý Pythagoras"
A, B = 3, 4


class PythagorasS1(VnScene):
    def construct(self):
        self.title(TITLE)
        eq = MathTex(r"a^2+b^2=c^2", font_size=84).move_to(ORIGIN)
        sub = self.vn("Mối liên hệ giữa ba cạnh của tam giác vuông")
        sub.next_to(eq, DOWN, buff=0.7)
        self.play(FadeIn(sub), run_time=1.0)
        self.checkpoint(self.at(0.45), "eq")
        self.play(Write(eq), run_time=2.0)
        self.end_at()


class PythagorasS2(VnScene):
    def construct(self):
        self.title(TITLE, animate=False)
        fig = build_pythagoras_figure(A, B, labels="numeric")
        notes = VGroup(
            self.vn("Hai cạnh góc vuông: 3 và 4"),
            self.vn("Cạnh huyền: cạnh đối diện góc vuông"),
        ).arrange(DOWN, buff=0.5, aligned_edge=LEFT)
        place_right(notes)
        self.play(Create(fig.tri), Create(fig.right_angle), run_time=1.5)
        self.checkpoint(self.at(0.35), "legs")
        self.play(FadeIn(fig.leg_a_label), FadeIn(fig.leg_b_label), FadeIn(notes[0]), run_time=1.0)
        self.checkpoint(self.at(0.65), "hyp")
        self.play(FadeIn(fig.hyp_label), FadeIn(notes[1]), run_time=1.0)
        self.end_at()


class PythagorasS3(VnScene):
    def construct(self):
        self.title(TITLE, animate=False)
        fig = build_pythagoras_figure(A, B, labels="numeric")
        self.add(fig.tri, fig.right_angle, fig.leg_a_label, fig.leg_b_label, fig.hyp_label)
        notes = VGroup(
            self.vn("Hình vuông cạnh 3: diện tích 9", color=cfg.COLOR_A),
            self.vn("Hình vuông cạnh 4: diện tích 16", color=cfg.COLOR_B),
            self.vn("Hình vuông cạnh huyền: diện tích ?", color=cfg.COLOR_C),
        ).arrange(DOWN, buff=0.6, aligned_edge=LEFT)
        place_right(notes)
        self.play(FadeIn(fig.sq_a), FadeIn(fig.area_a), run_time=1.0)
        self.play(FadeIn(notes[0]), run_time=0.6)
        self.checkpoint(self.at(0.45), "sq_b")
        self.play(FadeIn(fig.sq_b), FadeIn(fig.area_b), run_time=1.0)
        self.play(FadeIn(notes[1]), run_time=0.6)
        self.checkpoint(self.at(0.72), "sq_c")
        self.play(FadeIn(fig.sq_c), FadeIn(notes[2]), run_time=1.0)
        self.end_at()


class PythagorasS4(VnScene):
    def construct(self):
        self.title(TITLE, animate=False)
        fig = build_pythagoras_figure(A, B, labels="numeric")
        self.add(fig.group)
        eq = MathTex("9", "+", "16", "=", "25", font_size=cfg.MATH_FONT_SIZE + 10)
        eq[0].set_color(cfg.COLOR_A)
        eq[2].set_color(cfg.COLOR_B)
        eq[4].set_color(cfg.COLOR_C)
        res = MathTex(r"5^2=25", font_size=cfg.MATH_FONT_SIZE, color=cfg.COLOR_C)
        grp = VGroup(eq, res).arrange(DOWN, buff=0.7)
        place_right(grp)
        self.play(Write(eq[:3]), run_time=1.5)
        self.checkpoint(self.at(0.4), "sum")
        self.play(Write(eq[3:]), run_time=1.2)
        self.checkpoint(self.at(0.7), "root")
        self.play(Write(res), run_time=1.0)
        self.end_at()


class PythagorasS5(VnScene):
    def construct(self):
        self.title(TITLE, animate=False)
        fig = build_pythagoras_figure(A, B, labels="symbolic")
        self.add(fig.group)
        eq = MathTex(r"a^2+b^2=c^2", font_size=64, color=cfg.COLOR_C)
        hint = self.vn("Hãy thử với tam giác vuông khác!")
        grp = VGroup(eq, hint).arrange(DOWN, buff=0.8)
        place_right(grp)
        self.play(Write(eq), run_time=1.8)
        self.checkpoint(self.at(0.7), "hint")
        self.play(FadeIn(hint), run_time=1.0)
        self.end_at()
