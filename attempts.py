"""Ghi attempts.jsonl (ESC-G2-1 §D). ĐỊNH DẠNG CỤC BỘ của G2 (S4/ADR-028): bảng attempts ở DB có CHECK stage
chỉ gồm codegen/render/lint/vision/math và không có cột words, audio_s, cost_usd; ánh xạ sang DB là ESC ở G4a.
Thuần Python."""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Optional

from pipeline import config as cfg

# §D: G2 chỉ cài plan, tts, codegen, render_draft, render_final, audio_gate, job_summary; phần còn lại giữ tên cho G3.
STAGES = ("plan", "verify_math", "tts", "codegen", "render_draft", "lint", "vision", "render_final",
          "audio_gate", "job_summary")
COMMON_FIELDS = ("ts", "job_id", "run_id", "stage", "scene_idx", "attempt_no", "ok", "error_class", "error_text",
                 "code_hash", "tokens_in", "tokens_out", "cost_usd", "model", "prompt_version", "schema_version",
                 "config_hash")
MAX_ERROR_TEXT = 4000
_CALLER_FIELDS = ("tokens_in", "tokens_out", "cost_usd", "model")   # bên gọi điền qua tham số mở rộng
_SECRET = re.compile(r"(sk-[A-Za-z0-9_\-]{16,}|eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"
                     r"|x-worker-token\s*[:=]\s*\S+|(?:api[_-]?key|service[_-]?role[_-]?key)\s*[:=]\s*\S+)", re.I)


def redact(text: Optional[str]) -> Optional[str]:
    """Che khóa API/JWT/token nếu lỡ lọt vào stderr hay thông báo lỗi, rồi cắt độ dài."""
    if text is None:
        return None
    text = _SECRET.sub("[ĐÃ CHE]", text)
    return text if len(text) <= MAX_ERROR_TEXT else text[:MAX_ERROR_TEXT] + "…[cắt]"


def code_hash(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()[:16]


def config_hash(config_dict: dict) -> str:
    blob = json.dumps(config_dict, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def tts_fields(*, voice: str, words: int, audio_s: float, pad_s: float = 0.0, provider: str = "edge-tts") -> dict:
    """Trường riêng của stage tts (một dòng mỗi cảnh)."""
    return {"voice": voice, "tts_provider": provider, "words": int(words), "audio_s": round(audio_s, 3),
            "words_per_sec": round(words / audio_s, 3) if audio_s > 0 else None, "pad_s": round(pad_s, 3)}


class AttemptLog:
    """Ghi mỗi lần thử một dòng JSON (UTF-8). An toàn đa luồng; mỗi dòng được flush ngay (không mất khi sập)."""

    def __init__(self, path: Path, *, job_id: Optional[str] = None, run_id: Optional[str] = None,
                 config_hash_value: Optional[str] = None, prompt_version: Optional[str] = None,
                 schema_version: Optional[int] = None, clock=time.time) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.defaults = {
            "job_id": job_id, "run_id": run_id, "config_hash": config_hash_value,
            "prompt_version": prompt_version or cfg.PROMPT_VERSION,
            "schema_version": schema_version if schema_version is not None else cfg.SCRIPT_SCHEMA_VERSION,
        }
        self._lock = threading.Lock()
        self._clock = clock
        self.count = 0

    def record(self, stage: str, *, ok: bool, scene_idx: Optional[int] = None, attempt_no: int = 1,
               error_class: Optional[str] = None, error_text: Optional[str] = None, code: Optional[str] = None,
               **extra: Any) -> dict:
        if stage not in STAGES:
            raise ValueError(f"stage không hợp lệ: {stage!r}; có: {STAGES}")
        if ok and error_class:
            raise ValueError("ok=True thì không được có error_class")
        if not ok and not error_class:
            raise ValueError("ok=False thì phải có error_class (mọi lần thử hỏng đều phân loại)")
        clash = set(extra) & (set(COMMON_FIELDS) - set(_CALLER_FIELDS))
        if clash:
            raise ValueError(f"trường chung không được truyền qua extra: {sorted(clash)}")
        row = {k: None for k in COMMON_FIELDS}
        row.update(self.defaults)
        row.update({"ts": round(self._clock(), 3), "stage": stage, "scene_idx": scene_idx, "attempt_no": attempt_no,
                    "ok": bool(ok), "error_class": error_class, "error_text": redact(error_text),
                    "code_hash": code_hash(code) if code is not None else None})
        for k in _CALLER_FIELDS:
            if k in extra:
                row[k] = extra.pop(k)
        row.update({k: (redact(v) if isinstance(v, str) else v) for k, v in extra.items()})
        line = json.dumps(row, ensure_ascii=False, default=str)
        with self._lock:
            with self.path.open("a", encoding="utf-8", newline="\n") as f:
                f.write(line + "\n")
                f.flush()
            self.count += 1
        return row


def read_attempts(path: Path) -> list[dict]:
    rows = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").split("\n"), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise ValueError(f"{path}: dòng {n} không phải JSON ({e.msg})") from e
    return rows
