"""VectorAdd: cộng hai vector trong mặt phẳng theo quy tắc đầu-nối-đuôi và theo thành phần.

Signature:
    VectorAdd(u: tuple[float, float] = (2, 1), v: tuple[float, float] = (1, 3), duration: float = 10.0)

usage_rules:
    - u, v có thành phần không âm, mỗi thành phần <= 8 để mặt phẳng không quá dày.
    - Mặt phẳng nằm nửa trái (tỉ lệ hai trục bằng nhau), phép tính theo thành phần nằm nửa phải.
    - Chỉ cho phép cộng hai vector; muốn trừ hãy dùng mẫu khác (chưa có trong G1).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from manim import DOWN, DR, LEFT, UL, Arrow, Axes, Create, FadeIn, MathTex, VGroup, Write

from pipeline import config as cfg
from pipeline.scene_lib.base import VnScene, place_right
from pipeline.scene_lib.geometry import region_center, region_size


def _fmt(x: float) -> str:
    return f"{x:g}"


@dataclass
class VectorPlane:
    axes: Axes

    def pt(self, x: float, y: float):
        return self.axes.c2p(x, y)

    def arrow(self, p0, p1, color: str) -> Arrow:
        return Arrow(self.pt(*p0), self.pt(*p1), buff=0, color=color, stroke_width=6)


def make_vector_plane(u, v, region=cfg.LEFT_REGION) -> VectorPlane:
    xmax = math.ceil(u[0] + v[0]) + 1
    ymax = math.ceil(u[1] + v[1]) + 1
    rw, rh = region_size(region)
    unit = min(rw * 0.85 / xmax, rh * 0.80 / ymax)  # cùng tỉ lệ hai trục
    axes = Axes(
        x_range=[0, xmax, 1], y_range=[0, ymax, 1], x_length=unit * xmax, y_length=unit * ymax,
        tips=False, axis_config={"include_numbers": True, "font_size": 22, "color": cfg.COLOR_AXIS},
    )
    cx, cy = region_center(region)
    axes.move_to([cx, cy, 0])
    return VectorPlane(axes)


def vec_label(tex: str, color: str) -> MathTex:
    return MathTex(tex, font_size=cfg.LABEL_FONT_SIZE + 6, color=color)


def algebra_lines(u, v) -> VGroup:
    s = (u[0] + v[0], u[1] + v[1])
    fs = cfg.MATH_FONT_SIZE
    return VGroup(
        MathTex(rf"\vec{{u}}=({_fmt(u[0])},{_fmt(u[1])})", font_size=fs, color=cfg.COLOR_A),
        MathTex(rf"\vec{{v}}=({_fmt(v[0])},{_fmt(v[1])})", font_size=fs, color=cfg.COLOR_B),
        MathTex(rf"\vec{{u}}+\vec{{v}}=({_fmt(u[0])}+{_fmt(v[0])},\,{_fmt(u[1])}+{_fmt(v[1])})",
                font_size=fs - 6),
        MathTex(rf"=({_fmt(s[0])},{_fmt(s[1])})", font_size=fs, color=cfg.COLOR_C),
    ).arrange(DOWN, buff=0.4, aligned_edge=LEFT)


class VectorAdd(VnScene):
    def __init__(self, u=(2, 1), v=(1, 3), **kwargs):
        kwargs.setdefault("duration", 10.0)
        super().__init__(**kwargs)
        self.u, self.v = tuple(u), tuple(v)

    def construct(self):
        u, v = self.u, self.v
        s = (u[0] + v[0], u[1] + v[1])
        self.title("Cộng hai vector")
        vp = make_vector_plane(u, v)
        self.play(Create(vp.axes), run_time=1.0)
        au = vp.arrow((0, 0), u, cfg.COLOR_A)
        av = vp.arrow((0, 0), v, cfg.COLOR_B)
        lu = vec_label(r"\vec{u}", cfg.COLOR_A).next_to(au.get_center(), DR, buff=0.1)
        lv = vec_label(r"\vec{v}", cfg.COLOR_B).next_to(av.get_center(), UL, buff=0.15)
        self.play(Create(au), FadeIn(lu), Create(av), FadeIn(lv), run_time=1.2)
        self.checkpoint(self.at(0.3), "shift")
        av2 = vp.arrow(u, s, cfg.COLOR_B)
        self.play(Create(av2), run_time=1.0)
        asum = vp.arrow((0, 0), s, cfg.COLOR_C)
        lsum = vec_label(r"\vec{u}+\vec{v}", cfg.COLOR_C).next_to(asum.get_center(), UL, buff=0.2)
        self.play(Create(asum), FadeIn(lsum), run_time=1.0)
        self.checkpoint(self.at(0.55), "algebra")
        lines = algebra_lines(u, v)
        place_right(lines)
        for i, line in enumerate(lines):
            self.play(Write(line), run_time=0.7)
            self.checkpoint(self.at(0.55 + 0.1 * (i + 1)), f"eq{i}")
        self.end_at()
