"""VnScene: lớp cảnh nền cho Toán Hoạt Họa (chữ tiếng Việt, vùng an toàn, đồng bộ thời gian)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from manim import DOWN, UP, FadeIn, Scene, Text
from manim import config as manim_config

from pipeline import config as cfg
from pipeline.scene_lib.geometry import (
    clamp_center,
    overflow_of_box,
    region_center,
    shrink_factor,
)

# Re-export để cảnh khác dùng chung
LEFT_REGION = cfg.LEFT_REGION
RIGHT_REGION = cfg.RIGHT_REGION
FULL_REGION = cfg.FULL_REGION


def overflow_of(mob) -> float:
    """Độ vượt của mobject ra ngoài vùng an toàn (0 nếu nằm trong hoặc rỗng)."""
    try:
        left, right = float(mob.get_left()[0]), float(mob.get_right()[0])
        bottom, top = float(mob.get_bottom()[1]), float(mob.get_top()[1])
    except Exception:  # mobject rỗng (không có điểm)
        return 0.0
    return overflow_of_box(left, right, bottom, top)


def fit_in(mob, region, *, max_scale: float = 1.0):
    """Thu nhỏ (nếu cần) cho vừa vùng rồi đặt vào tâm vùng."""
    k = shrink_factor(mob.width, mob.height, region, max_scale=max_scale)
    if abs(k - 1.0) > 1e-9:
        mob.scale(k)
    cx, cy = region_center(region)
    mob.move_to([cx, cy, 0])
    return mob


def place_in(mob, region, fx: float = 0.5, fy: float = 0.5):
    """Thu nhỏ cho vừa vùng rồi đặt tâm tại (fx, fy) trong vùng (0..1), kẹp để không tràn."""
    k = shrink_factor(mob.width, mob.height, region)
    if k < 1.0:
        mob.scale(k)
    x0, x1, y0, y1 = region
    cx = x0 + fx * (x1 - x0)
    cy = y0 + fy * (y1 - y0)
    cx, cy = clamp_center(cx, cy, mob.width, mob.height, region)
    mob.move_to([cx, cy, 0])
    return mob


def place_left(mob, fx: float = 0.5, fy: float = 0.5):
    return place_in(mob, cfg.LEFT_REGION, fx, fy)


def place_right(mob, fx: float = 0.5, fy: float = 0.5):
    return place_in(mob, cfg.RIGHT_REGION, fx, fy)


@dataclass
class BoundsViolation:
    t: float
    kind: str
    overflow: float


class VnScene(Scene):
    """Cảnh nền.

    - vn(text): chữ tiếng Việt bằng Text(font=...) (ADR-009); tự thu nhỏ nếu rộng hơn khung.
    - title(text): tiêu đề to_edge(UP) với lề tối thiểu.
    - checkpoint(t): chờ đến giây thứ t của cảnh; checkpoint() không tham số chỉ kiểm tra bố cục;
      at(f) đổi tỉ lệ 0..1 thành giây.
    - end_at(t=None): chờ đến hết thời lượng mục tiêu (mặc định = độ dài audio của cảnh).
    - Sau mỗi play()/checkpoint() ghi nhận mobject vượt vùng an toàn vào bounds_violations.
    Gắn mob.allow_offscreen = True cho mobject cố ý tràn khung (nền, v.v.).
    """

    def __init__(self, *args, duration: float = cfg.DEFAULT_SCENE_S, **kwargs):
        super().__init__(*args, **kwargs)
        # Không đặt tên 'duration': Scene của Manim đã dùng thuộc tính đó.
        self.target_duration = float(duration)
        self.bounds_violations: list[BoundsViolation] = []
        self.drift: list[tuple[str, float]] = []
        self.checkpoints: list[tuple[str, float]] = []
        self._seen_overflow: set[int] = set()

    # ---- chữ ----
    def vn(self, text: str, *, size: int = cfg.BODY_FONT_SIZE, color: str = cfg.COLOR_TEXT,
           weight: str = "NORMAL", max_width: Optional[float] = None, **kwargs) -> Text:
        t = Text(text, font=cfg.FONT_VN, font_size=size, color=color, weight=weight, **kwargs)
        limit = max_width if max_width is not None else 2 * cfg.SAFE_X
        if t.width > limit:
            t.scale(limit / t.width)
        return t

    def title(self, text: str, *, animate: bool = True) -> Text:
        t = self.vn(text, size=cfg.TITLE_FONT_SIZE, weight="BOLD")
        t.to_edge(UP, buff=cfg.MARGIN)
        if animate:
            self.play(FadeIn(t, shift=DOWN * 0.2), run_time=0.6)
        else:
            self.add(t)
        return t

    # ---- thời gian ----
    @property
    def elapsed(self) -> float:
        return float(self.renderer.time)

    def at(self, frac: float) -> float:
        return frac * self.target_duration

    def checkpoint(self, t: Optional[float] = None, label: Optional[str] = None) -> None:
        """ADR-014. Hai dạng song song:
        - checkpoint(): chỉ kiểm tra bố cục (_audit), KHÔNG chờ.
        - checkpoint(t, label=None): chờ đến giây t của cảnh rồi kiểm tra bố cục.
        """
        if t is None:
            self._audit()
            return
        remaining = t - self.elapsed
        if remaining >= 1.0 / manim_config.frame_rate:
            self.wait(remaining)
        elif remaining < -cfg.DRIFT_WARN_S:
            self.drift.append((label or f"{t:.2f}s", -remaining))
        self.checkpoints.append((label or f"{t:.2f}s", self.elapsed))
        self._audit()

    def end_at(self, t: Optional[float] = None) -> None:
        self.checkpoint(self.target_duration if t is None else t, "end")

    # ---- kiểm tra bố cục ----
    def play(self, *args, **kwargs):
        super().play(*args, **kwargs)
        self._audit()

    def _audit(self) -> None:
        for m in self.mobjects:
            if getattr(m, "allow_offscreen", False) or id(m) in self._seen_overflow:
                continue
            ov = overflow_of(m)
            if ov > cfg.BOUNDS_TOLERANCE:
                self._seen_overflow.add(id(m))
                self.bounds_violations.append(BoundsViolation(self.elapsed, type(m).__name__, ov))

    def assert_in_frame(self) -> None:
        if self.bounds_violations:
            detail = ", ".join(f"{v.kind}@{v.t:.1f}s vượt {v.overflow:.2f}" for v in self.bounds_violations)
            raise AssertionError("Mobject vượt vùng an toàn: " + detail)
