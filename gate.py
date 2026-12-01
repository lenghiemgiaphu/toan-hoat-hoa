"""Cổng thời lượng (ADR-027). Thuần Python, không cần Manim.

Cổng cứng là TỔNG `audio_s` đo thật sau TTS, phải nằm trong [VIDEO_MIN_S; AUDIO_MAX_S] = [45; 59].
Quy trình, từ rẻ đến đắt:
  1. đạt                    -> verdict "pass"
  2. [43; 45)               -> verdict "pad": thêm khoảng lặng cuối cảnh (<= 0,5 s mỗi cảnh, <= 2 s tổng), không gọi LLM
  3. < 43 hoặc > 59         -> verdict "replan": hỏi lại Planner 1 lần (tính vào PLANNER_MAX_CALLS)
  4. vẫn ngoài khoảng/hết lượt gọi -> verdict "fail": error_class DURATION_GATE, mã công khai GENERATION_FAILED
Chưa làm ở v1: tăng tốc TTS hay cắt lời (đổi nội dung hoặc chất lượng giọng).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional, Sequence

from pipeline import config as cfg

PASS, PAD, REPLAN, FAIL = "pass", "pad", "replan", "fail"
EPS = 1e-6


@dataclass(frozen=True)
class GateResult:
    verdict: str
    total_audio_s: float
    range_s: tuple[float, float]
    pad_s: tuple[float, ...] = field(default_factory=tuple)   # theo từng cảnh; rỗng nếu không pad
    words_delta: Optional[int] = None                         # >0: cần THÊM từ, <0: cần BỚT (chỉ khi replan và biết số từ)
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.verdict in (PASS, PAD)

    def scene_durations(self, audio_s: Sequence[float]) -> list[float]:
        """T từng cảnh truyền cho cls(duration=T): audio_s + pad."""
        pads = self.pad_s or (0.0,) * len(audio_s)
        return [a + p for a, p in zip(audio_s, pads)]


def _pad_plan(audio_s: Sequence[float]) -> Optional[tuple[float, ...]]:
    """Chia đều phần thiếu cho mọi cảnh, làm tròn lên mili-giây để tổng >= VIDEO_MIN_S.
    Trả None nếu vượt trần mỗi cảnh / trần tổng."""
    n = len(audio_s)
    need = cfg.VIDEO_MIN_S - sum(audio_s)
    if need <= EPS:
        return (0.0,) * n
    per = math.ceil(need / n * 1000) / 1000
    if per > cfg.PAD_MAX_PER_SCENE_S + EPS or per * n > cfg.PAD_MAX_TOTAL_S + 0.005:
        return None
    return (per,) * n


def decide_duration(audio_s: Sequence[float], words: Optional[Sequence[int]] = None, *,
                    audio_replans_used: int = 0, planner_calls_used: int = 1) -> GateResult:
    """Quyết định theo tổng audio_s. `words` (số từ từng cảnh, cùng thứ tự) chỉ để tính words_delta."""
    if not audio_s:
        raise ValueError("audio_s rỗng")
    if words is not None and len(words) != len(audio_s):
        raise ValueError("words và audio_s phải cùng số cảnh")
    total = float(sum(audio_s))
    rng = (cfg.VIDEO_MIN_S, cfg.AUDIO_MAX_S)

    if rng[0] - EPS <= total <= rng[1] + EPS:
        return GateResult(PASS, total, rng, reason="trong khoảng")

    if cfg.AUDIO_PAD_FLOOR_S - EPS <= total < rng[0]:
        plan = _pad_plan(audio_s)
        if plan is not None:
            return GateResult(PAD, total, rng, pad_s=plan,
                              reason=f"thiếu {rng[0] - total:.2f}s, thêm khoảng lặng")
        # không pad được trong trần cho phép -> xử lý như ngoài khoảng

    can_replan = (audio_replans_used < cfg.AUDIO_GATE_MAX_REPLANS
                  and planner_calls_used < cfg.PLANNER_MAX_CALLS)
    side = "ngắn" if total < rng[0] else "dài"
    if can_replan:
        delta = None
        if words is not None and total > 0:
            wps = sum(words) / total                      # tốc độ đọc đo thật của chính lần này
            target = (cfg.VIDEO_MIN_S + cfg.AUDIO_MAX_S) / 2
            delta = round((target - total) * wps)
        return GateResult(REPLAN, total, rng, words_delta=delta, reason=f"quá {side}: {total:.2f}s")
    return GateResult(FAIL, total, rng, reason=f"quá {side}: {total:.2f}s và hết lượt hỏi lại Planner")


def file_total_warning(total_s: float) -> Optional[str]:
    """ADR-027: tổng của FILE CUỐI ngoài [45; 60] chỉ ghi nhận và cảnh báo, không làm job hỏng."""
    if total_s < cfg.VIDEO_MIN_S - EPS or total_s > cfg.VIDEO_MAX_S + EPS:
        return f"file cuối {total_s:.2f}s nằm ngoài {cfg.VIDEO_MIN_S:g}-{cfg.VIDEO_MAX_S:g}s"
    return None


def build_replan_feedback(audio_s: Sequence[float], words: Sequence[int], result: GateResult) -> str:
    """Phản hồi gửi lại Planner (tiếng Việt): Σ đo được, số từ và audio_s từng cảnh, số từ cần thêm/bớt."""
    rows = "\n".join(f"- scene_{i}: {w} từ, đọc mất {a:.1f} giây"
                     for i, (w, a) in enumerate(zip(words, audio_s), 1))
    verb = ""
    if result.words_delta:
        verb = (f"\nCần {'THÊM' if result.words_delta > 0 else 'BỚT'} khoảng {abs(result.words_delta)} từ "
                f"trên tổng lời thoại (giữ mỗi cảnh {cfg.SCENE_WORDS_MIN}-{cfg.SCENE_WORDS_MAX} từ).")
    return (f"Lời thoại đọc thật mất tổng {result.total_audio_s:.1f} giây; yêu cầu "
            f"{result.range_s[0]:g}-{result.range_s[1]:g} giây.\n{rows}{verb}\n"
            "Viết lại kịch bản với độ dài lời thoại phù hợp, giữ nguyên ý chính.")
