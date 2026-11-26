"""TTS: giao diện TTSProvider, EdgeTTSProvider, normalize_for_tts."""
from __future__ import annotations

import asyncio
import re
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Callable, Optional

from pipeline import config as cfg
from pipeline import media


class TTSError(RuntimeError):
    """Không tổng hợp được giọng đọc sau khi đã thử lại."""


# --------------------------------------------------------------------------
# Chuẩn hoá lời thoại
# --------------------------------------------------------------------------
_ALPHA = r"[^\W\d_]"


def _binary_minus(m: re.Match) -> str:
    prev, sp1, sp2 = m.group(1), m.group(2), m.group(3)
    if not sp1 and not sp2:
        left = re.search(rf"{_ALPHA}+$", m.string[: m.end(1)])
        right = re.match(rf"{_ALPHA}+", m.string[m.end():])
        if left and right and len(left.group(0)) >= 2 and len(right.group(0)) >= 2:
            return f"{prev} "  # từ ghép có gạch nối, không phải phép trừ
    return f"{prev} trừ "


def _sqrt_group(m: re.Match) -> str:
    inner = m.group(1).strip()
    tail = " hết căn " if re.search(r"[\s+\-−*/^×÷=]", inner) else " "
    return f" căn bậc hai của {inner}{tail}"


def normalize_for_tts(text: str) -> str:
    """Đổi ký hiệu toán thành chữ để TTS đọc đúng.

    Quy ước: '+' cộng, '-' trừ, '*' nhân, '÷' chia, '=' bằng, '^2' bình phương,
    '^3' lập phương, '^n' mũ n, căn bậc hai, pi, tích phân, a/b đọc 'a phần b';
    riêng '/' ngay sau số mũ (3^3/3, x^2/2, 2^10/4) đọc 'chia'.
    Số thập phân dùng dấu phẩy; '1.000.000' (từ hai nhóm 3 chữ số) là dấu ngăn nghìn,
    còn 'a.bcd' luôn là số thập phân. Dấu '–' (en dash) giữa hai số là 'đến'.
    Hạn chế: không hỗ trợ ngoặc lồng nhau trong căn.
    """
    s = text or ""
    s = s.replace("$", "")
    s = s.replace("²", "^2").replace("³", "^3")

    # LaTeX đơn giản
    s = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"\1 phần \2", s)
    s = re.sub(r"\\sqrt\{([^{}]*)\}", r"√(\1)", s)
    s = s.replace("\\pi", " pi ").replace("π", " pi ")
    s = s.replace("\\int", "∫").replace("\\cdot", "*").replace("\\times", "×").replace("\\div", "÷")
    s = s.replace("\\le", "≤").replace("\\ge", "≥").replace("\\neq", "≠")

    # Số
    s = re.sub(r"\b\d{1,3}(?:\.\d{3}){2,}\b", lambda m: m.group(0).replace(".", ""), s)
    s = re.sub(r"(?<=\d)\.(?=\d)", ",", s)

    # Khoảng số bằng en dash
    s = re.sub(r"(?<=\d)\s*–\s*(?=\d)", " đến ", s)
    s = s.replace("–", "-")

    # Căn
    s = re.sub(r"(?:sqrt|√)\s*\(([^()]*)\)", _sqrt_group, s)
    s = re.sub(r"√\s*([A-Za-z0-9]+(?:,[0-9]+)?)", r" căn bậc hai của \1 ", s)

    # Tích phân
    s = re.sub(
        r"∫\s*_\s*\{?([^\s^{}]+)\}?\s*\^\s*\{?([^\s{}]+)\}?",
        r" tích phân từ \1 đến \2 của ",
        s,
    )
    has_integral = "∫" in s or "tích phân" in s
    s = s.replace("∫", " tích phân ")
    if has_integral:
        s = re.sub(r"\bd([a-z])\b", r"đê \1", s)

    # Luỹ thừa
    s = re.sub(r"\^\s*\{?\s*2\s*\}?(?!\d)", " bình phương ", s)
    s = re.sub(r"\^\s*\{?\s*3\s*\}?(?!\d)", " lập phương ", s)
    s = re.sub(r"\^\s*\{?\s*(-?[A-Za-z0-9]+)\s*\}?", r" mũ \1 ", s)

    # '/' ngay sau số mũ (3^3/3, x^2/2, 2^10/4) là phép chia, không phải phân số: đọc 'chia'.
    s = re.sub(r"(bình phương|lập phương|mũ\s+-?[A-Za-z0-9]+)\s*/\s*(?=[\w(])", r"\1 chia ", s)

    # Phân số a/b (chỉ khi hai vế là số, một chữ cái hoặc ngoặc)
    tok_l = r"(\b\d+(?:,\d+)?|\b[A-Za-z]\b|\))"
    tok_r = r"(\d+(?:,\d+)?\b|\b[A-Za-z]\b|\()"
    s = re.sub(tok_l + r"\s*/\s*" + tok_r, r"\1 phần \2", s)

    # Dấu âm (một ngôi) rồi phép trừ hai ngôi
    s = re.sub(r"(^|[(=+*×÷/<>≤≥≠]|[-−]|mũ)\s*[-−](?=[\w(])", r"\1 âm ", s)
    s = re.sub(r"([\w)])(\s*)[-−](\s*)(?=[\w(])", _binary_minus, s)

    # Toán tử còn lại
    for sym, word in (
        ("≤", " nhỏ hơn hoặc bằng "), ("≥", " lớn hơn hoặc bằng "), ("≠", " khác "),
        ("≈", " xấp xỉ "), ("=", " bằng "), ("<", " nhỏ hơn "), (">", " lớn hơn "),
        ("+", " cộng "), ("÷", " chia "), ("%", " phần trăm "), ("°", " độ "),
    ):
        s = s.replace(sym, word)
    s = re.sub(r"[*×·⋅]", " nhân ", s)

    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    return s.strip()


def voice_key(voice: Optional[str] = None) -> str:
    """Khoá ngắn của giọng ('hoaimy', 'namminh') từ khoá ngắn, tên đầy đủ hoặc None (mặc định)."""
    full = resolve_voice(voice)
    return next(k for k, v in cfg.VOICES.items() if v == full)


def words_per_sec(voice: Optional[str] = None) -> float:
    return cfg.TTS_WORDS_PER_SEC_BY_VOICE.get(voice_key(voice), cfg.TTS_WORDS_PER_SEC)


def estimate_duration_s(text: str, voice: Optional[str] = None) -> float:
    """ƯỚC LƯỢNG thận trọng độ dài đọc (giây) theo số từ và giọng; chỉ dùng khi chạy --no-tts."""
    words = len(text.split())
    return max(cfg.MIN_ESTIMATE_S, words / words_per_sec(voice))


def max_words_for(duration_s: float, voice: Optional[str] = None) -> int:
    """Số từ tối đa để lời thoại đọc không quá duration_s (dùng giới hạn trong prompt PLANNER)."""
    return int(duration_s * words_per_sec(voice))


# --------------------------------------------------------------------------
# Provider
# --------------------------------------------------------------------------
class TTSProvider(ABC):
    @abstractmethod
    def synthesize(self, text: str, out_path: str | Path, voice: Optional[str] = None) -> float:
        """Tạo file âm thanh tại out_path, trả về độ dài (giây)."""


def resolve_voice(voice: Optional[str]) -> str:
    if not voice:
        return cfg.DEFAULT_VOICE
    if voice in cfg.VOICES:
        return cfg.VOICES[voice]
    if voice in cfg.VOICES.values():
        return voice
    raise ValueError(f"Giọng không được hỗ trợ: {voice!r}. Dùng một trong {sorted(cfg.VOICES)}")


def _default_factory(text: str, voice: str) -> Any:
    import edge_tts  # import muộn để module dùng được khi chưa cài edge-tts

    return edge_tts.Communicate(text, voice)


class EdgeTTSProvider(TTSProvider):
    """edge-tts (không chính thức, có thể hỏng — ADR-006). Có retry + timeout."""

    def __init__(
        self,
        *,
        timeout_s: float = cfg.TTS_TIMEOUT_S,
        max_attempts: int = cfg.TTS_MAX_ATTEMPTS,
        backoff_s: float = cfg.TTS_BACKOFF_S,
        communicate_factory: Optional[Callable[[str, str], Any]] = None,
        duration_fn: Optional[Callable[[Path], float]] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout_s = timeout_s
        self.max_attempts = max(1, max_attempts)
        self.backoff_s = backoff_s
        self._factory = communicate_factory or _default_factory
        self._duration = duration_fn or media.probe_duration
        self._sleep = sleep_fn

    async def _save(self, text: str, voice: str, path: Path) -> None:
        comm = self._factory(text, voice)
        await asyncio.wait_for(comm.save(str(path)), timeout=self.timeout_s)

    def synthesize(self, text: str, out_path: str | Path, voice: Optional[str] = None) -> float:
        if not text or not text.strip():
            raise ValueError("Văn bản rỗng")
        voice_name = resolve_voice(voice)
        path = Path(out_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        last: Optional[BaseException] = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                asyncio.run(self._save(text, voice_name, path))
                if not path.exists() or path.stat().st_size == 0:
                    raise TTSError("edge-tts không tạo ra dữ liệu âm thanh")
                return float(self._duration(path))
            except Exception as e:  # noqa: BLE001 - mọi lỗi mạng/dịch vụ đều đáng thử lại
                last = e
                path.unlink(missing_ok=True)
                if attempt < self.max_attempts:
                    self._sleep(self.backoff_s * attempt)
        raise TTSError(
            f"Không tạo được giọng đọc sau {self.max_attempts} lần thử "
            f"({type(last).__name__}: {last})"
        ) from last
