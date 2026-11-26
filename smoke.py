"""Cảnh kiểm tra môi trường: chữ tiếng Việt có dấu + MathTex x^2+y^2=z^2 (bằng chứng bước 1)."""
from __future__ import annotations

from manim import DOWN, ORIGIN, MathTex, VGroup, Write

from pipeline.scene_lib.base import VnScene


class SmokeScene(VnScene):
    def construct(self):
        self.title("Kiểm tra môi trường")
        hello = self.vn("Học toán thật vui", size=56)
        eq = MathTex(r"x^2+y^2=z^2", font_size=64)
        VGroup(hello, eq).arrange(DOWN, buff=0.8).move_to(ORIGIN)
        self.play(Write(hello), run_time=1.5)
        self.play(Write(eq), run_time=1.5)
        self.end_at()
