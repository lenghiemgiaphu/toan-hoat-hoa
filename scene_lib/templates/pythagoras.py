"""PythagorasProof: chứng minh định lý Pythagoras bằng hình học (hình vuông dựng trên ba cạnh).

Signature:
    PythagorasProof(a: float = 3, b: float = 4, duration: float = 10.0)

usage_rules:
    - Chỉ dùng cho tam giác vuông; a, b là hai cạnh góc vuông, c = sqrt(a^2 + b^2) tự tính.
    - Nên dùng bộ ba nguyên (3-4-5, 5-12-13, 8-15-17); a, b nên ở khoảng 1..15.
    - Hình nằm nửa trái, các dòng đại số nằm nửa phải; không thêm mobject vào hai vùng này.
    - Cảnh dài khoảng 7 giây hoạt hoạ; đặt duration lớn hơn 8 giây để không bị trễ nhịp.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from manim import DOWN, Create, FadeIn, MathTex, Polygon, VGroup, Write

from pipeline import config as cfg
from pipeline.scene_lib.base import VnScene, place_right
from pipeline.scene_lib.geometry import region_center, region_size


def _fmt(x: float) -> str:
    return f"{x:g}"


@dataclass
class PythagorasFigure:
    tri: Polygon
    right_angle: Polygon
    sq_a: Polygon
    sq_b: Polygon
    sq_c: Polygon
    leg_a_label: MathTex
    leg_b_label: MathTex
    hyp_label: MathTex
    area_a: MathTex
    area_b: MathTex
    area_c: MathTex
    group: VGroup


def build_pythagoras_figure(a: float, b: float, labels: str = "numeric",
                            region=cfg.LEFT_REGION) -> PythagorasFigure:
    """Dựng hình: tam giác vuông (góc vuông ở gốc) + ba hình vuông, đặt giữa `region`.
    labels: 'numeric' (3, 4, 9, 16, 25) hoặc 'symbolic' (a, b, a^2, b^2, c^2)."""
    c = math.hypot(a, b)
    rw, rh = region_size(region)
    s = 0.92 * min(rw / (a + 2 * b), rh / (2 * a + b))
    pa, pb = a * s, b * s
    O = np.array([0.0, 0.0, 0.0])
    P = np.array([pa, 0.0, 0.0])
    Q = np.array([0.0, pb, 0.0])
    n = np.array([pb, pa, 0.0])  # pháp tuyến hướng ra ngoài của cạnh huyền

    def sq_style(color):
        return dict(color=cfg.COLOR_TEXT, stroke_width=2, fill_color=color, fill_opacity=0.45)

    tri = Polygon(O, P, Q, color=cfg.COLOR_TEXT, stroke_width=3, fill_color=cfg.COLOR_TEXT, fill_opacity=0.12)
    k = 0.25
    right_angle = Polygon(O, np.array([k, 0, 0.0]), np.array([k, k, 0.0]), np.array([0, k, 0.0]),
                          color=cfg.COLOR_TEXT, stroke_width=2, fill_opacity=0)
    sq_a = Polygon(O, P, P + [0, -pa, 0], O + [0, -pa, 0], **sq_style(cfg.COLOR_A))
    sq_b = Polygon(O, Q, Q + [-pb, 0, 0], O + [-pb, 0, 0], **sq_style(cfg.COLOR_B))
    sq_c = Polygon(P, Q, Q + n, P + n, **sq_style(cfg.COLOR_C))

    fs = cfg.LABEL_FONT_SIZE + 6
    if labels == "numeric":
        ta, tb, tc = _fmt(a * a), _fmt(b * b), _fmt(round(c * c, 6))
        la, lb = _fmt(a), _fmt(b)
    else:
        ta, tb, tc, la, lb = "a^2", "b^2", "c^2", "a", "b"
    area_a = MathTex(ta, font_size=fs).move_to(sq_a.get_center())
    area_b = MathTex(tb, font_size=fs).move_to(sq_b.get_center())
    area_c = MathTex(tc, font_size=fs).move_to(sq_c.get_center())
    leg_a = MathTex(la, font_size=fs).move_to([pa / 2, 0.3, 0])
    leg_b = MathTex(lb, font_size=fs).move_to([0.3, pb / 2, 0])
    inward = -n / np.linalg.norm(n)
    hyp = MathTex("c", font_size=fs).move_to((P + Q) / 2 + inward * 0.35)

    group = VGroup(tri, right_angle, sq_a, sq_b, sq_c, area_a, area_b, area_c, leg_a, leg_b, hyp)
    cx, cy = region_center(region)
    group.move_to([cx, cy, 0])
    return PythagorasFigure(tri, right_angle, sq_a, sq_b, sq_c, leg_a, leg_b, hyp,
                            area_a, area_b, area_c, group)


def pythagoras_equations(a: float, b: float) -> VGroup:
    """Các dòng đại số (nửa phải): tổng quát -> thay số -> kết quả."""
    c = math.hypot(a, b)
    c2 = round(c * c, 6)
    last = rf"c={_fmt(c)}" if abs(c - round(c)) < 1e-9 else rf"c=\sqrt{{{_fmt(c2)}}}"
    lines = [
        MathTex(r"a^2+b^2=c^2", font_size=cfg.MATH_FONT_SIZE),
        MathTex(rf"{_fmt(a)}^2+{_fmt(b)}^2=c^2", font_size=cfg.MATH_FONT_SIZE),
        MathTex(rf"{_fmt(a * a)}+{_fmt(b * b)}={_fmt(c2)}", font_size=cfg.MATH_FONT_SIZE),
        MathTex(last, font_size=cfg.MATH_FONT_SIZE),
    ]
    return VGroup(*lines).arrange(DOWN, buff=0.45)


class PythagorasProof(VnScene):
    def __init__(self, a: float = 3, b: float = 4, **kwargs):
        kwargs.setdefault("duration", 10.0)
        super().__init__(**kwargs)
        self.a, self.b = a, b

    def construct(self):
        self.title("Định lý Pythagoras")
        fig = build_pythagoras_figure(self.a, self.b)
        eqs = pythagoras_equations(self.a, self.b)
        place_right(eqs)
        self.play(Create(fig.tri), Create(fig.right_angle), run_time=1.2)
        self.play(FadeIn(fig.leg_a_label), FadeIn(fig.leg_b_label), FadeIn(fig.hyp_label), run_time=0.8)
        self.checkpoint(self.at(0.3), "squares")
        self.play(FadeIn(fig.sq_a), FadeIn(fig.sq_b), FadeIn(fig.sq_c),
                  FadeIn(fig.area_a), FadeIn(fig.area_b), FadeIn(fig.area_c), run_time=1.5)
        self.checkpoint(self.at(0.5), "algebra")
        for i, line in enumerate(eqs):
            self.play(Write(line), run_time=0.8)
            self.checkpoint(self.at(0.5 + 0.1 * (i + 1)), f"eq{i}")
        self.end_at()
