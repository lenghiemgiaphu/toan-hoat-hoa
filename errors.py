"""Phân loại lỗi bằng quy tắc trên stderr (Sổ tay mục 6, ESC-G2-1 Q4). Thuần Python.

error_class: LATEX_ERROR, API_HALLUCINATION, TIMING_OVERFLOW, TIMEOUT, OOM, OTHER (Sổ tay) và
AST_VIOLATION, SYNTAX_ERROR, DURATION_GATE (Q4). Cột error_class / error_code ở DB là text tự do (Điều phối, Q4).
"""
from __future__ import annotations

import re
from typing import Optional

LATEX_ERROR = "LATEX_ERROR"
API_HALLUCINATION = "API_HALLUCINATION"
TIMING_OVERFLOW = "TIMING_OVERFLOW"
TIMEOUT = "TIMEOUT"
OOM = "OOM"
OTHER = "OTHER"
AST_VIOLATION = "AST_VIOLATION"
SYNTAX_ERROR = "SYNTAX_ERROR"
DURATION_GATE = "DURATION_GATE"

ALL_CLASSES = (LATEX_ERROR, API_HALLUCINATION, TIMING_OVERFLOW, TIMEOUT, OOM, OTHER,
               AST_VIOLATION, SYNTAX_ERROR, DURATION_GATE)
# DURATION_GATE là lỗi cấp job (không sửa được bằng cách sửa code một cảnh)
REPAIRABLE = frozenset(ALL_CLASSES) - {DURATION_GATE}

# Mã công khai thống nhất (API_CONTRACT) + thông điệp tiếng Việt, không lộ stack trace
PUBLIC_CODE = {c: "GENERATION_FAILED" for c in ALL_CLASSES}
PUBLIC_MESSAGE = {
    DURATION_GATE: "Không tạo được video đúng độ dài. Bạn thử lại với đề ngắn gọn hơn nhé.",
}
DEFAULT_PUBLIC_MESSAGE = "Không tạo được video cho đề này. Bạn thử diễn đạt lại đề rồi gửi lại nhé."

_LATEX_MARKERS = (
    "latex error converting to dvi", "! LaTeX Error", "! Undefined control sequence", "! Missing $ inserted",
    "! Missing } inserted", "! Missing { inserted", "! Extra }", "! Package ", "! Emergency stop",
    "! Double superscript", "! Double subscript", "! Misplaced", "! Illegal unit of measure", "dvisvgm",
)
_API_EXC = ("AttributeError", "NameError", "TypeError", "ImportError", "ModuleNotFoundError")
_OOM_MARKERS = ("MemoryError", "Cannot allocate memory", "std::bad_alloc", "Out of memory")
_EXC_LINE = re.compile(r"^(?:[A-Za-z_][\w.]*\.)?([A-Z][A-Za-z]*(?:Error|Exception|Exit|Interrupt))\b", re.M)


def last_exception_type(stderr: str) -> Optional[str]:
    """Tên ngoại lệ ở dòng cuối của traceback cuối cùng (None nếu không có)."""
    if "Traceback (most recent call last)" not in stderr:
        return None
    tail = stderr.rsplit("Traceback (most recent call last)", 1)[1]
    found = _EXC_LINE.findall(tail)
    return found[-1] if found else None


def classify(stderr: str, *, returncode: Optional[int] = None, timed_out: bool = False,
             timing_overflow: bool = False) -> str:
    """Phân loại một lần render thất bại hay có vấn đề.

    timed_out: tiến trình con bị giết vì quá giờ (sandbox đặt cờ này, không suy từ stderr).
    timing_overflow: bên gọi đã đo video dài hơn T quá dung sai (không có dấu vết trong stderr).
    Thứ tự ưu tiên: TIMEOUT > OOM > LATEX_ERROR > API_HALLUCINATION > TIMING_OVERFLOW > OTHER.
    """
    text = stderr or ""
    if timed_out:
        return TIMEOUT
    if returncode in (-9, 137) or any(m in text for m in _OOM_MARKERS):
        return OOM        # SIGKILL (OOM-killer hoặc RLIMIT) hoặc chữ MemoryError / bad_alloc trong stderr
    if any(m.lower() in text.lower() for m in _LATEX_MARKERS):
        return LATEX_ERROR
    exc = last_exception_type(text)
    if exc in _API_EXC or "unexpected keyword argument" in text:
        return API_HALLUCINATION
    if timing_overflow:
        return TIMING_OVERFLOW
    return OTHER


def evidence_tail(stderr: str, lines: int = 40) -> str:
    """40 dòng cuối của stderr (bằng chứng đưa cho REPAIR)."""
    return "\n".join((stderr or "").strip().splitlines()[-lines:])


def public_view(error_class: str, planner_refusal: Optional[str] = None) -> tuple[str, str]:
    """(error_code, error_public). Planner từ chối -> INVALID_PROMPT + lời giải thích văn bản thuần (Q3)."""
    if planner_refusal:
        return "INVALID_PROMPT", planner_refusal.strip()
    return PUBLIC_CODE.get(error_class, "GENERATION_FAILED"), PUBLIC_MESSAGE.get(error_class, DEFAULT_PUBLIC_MESSAGE)
