"""Bộ 30 đề dev (eval/dev_prompts.jsonl): nạp và kiểm cấu trúc (ESC-G2-1 §E, Q6). Thuần Python.

Đề do Điều phối soạn, chủ dự án duyệt; Worker KHÔNG viết đề. Mỗi dòng: id, topic, grade_level, prompt.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Optional

from pipeline import config as cfg

TOPICS = ("geometry", "calculus_graph", "vector", "discrete_math")
GRADES = ("8-9", "10-12", "advanced")
KEYS = frozenset({"id", "topic", "grade_level", "prompt"})
N_PROMPTS = 30
EXPECTED_IDS = tuple(f"dev_{i:02d}" for i in range(1, N_PROMPTS + 1))
# Ma trận chính xác do Điều phối chốt (Q6): chủ đề -> số đề ở mức (8-9, 10-12, advanced)
EXPECTED_MATRIX = {
    "geometry": (3, 3, 2),
    "calculus_graph": (2, 3, 3),
    "vector": (2, 2, 3),
    "discrete_math": (3, 2, 2),
}


class DevPromptsError(RuntimeError):
    pass


def normalize_prompt(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).lower().split())


def parse_bytes(raw: bytes) -> tuple[list[dict], list[str]]:
    """Trả (bản ghi đã parse được, danh sách lỗi cấp file/dòng)."""
    problems: list[str] = []
    if raw.startswith(b"\xef\xbb\xbf"):
        problems.append("file có BOM; cần UTF-8 không BOM")
        raw = raw[3:]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        return [], problems + [f"không phải UTF-8: {e}"]
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()                       # một dấu xuống dòng cuối file là bình thường
    records = []
    for n, line in enumerate(lines, 1):
        line = line.rstrip("\r")
        if not line.strip():
            problems.append(f"dòng {n}: dòng trống")
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as e:
            problems.append(f"dòng {n}: JSON không hợp lệ ({e.msg})")
            continue
        if not isinstance(obj, dict):
            problems.append(f"dòng {n}: không phải JSON object")
            continue
        records.append(obj)
    return records, problems


def validate_records(records: list[dict]) -> list[str]:
    """Danh sách lỗi (rỗng nghĩa là hợp lệ)."""
    problems: list[str] = []
    if len(records) != N_PROMPTS:
        problems.append(f"cần đúng {N_PROMPTS} đề, có {len(records)}")
    for i, r in enumerate(records, 1):
        keys = set(r)
        if keys != KEYS:
            problems.append(f"đề {i}: khóa sai (thừa {sorted(keys - KEYS)}, thiếu {sorted(KEYS - keys)})")
            continue
        if not all(isinstance(r[k], str) for k in KEYS):
            problems.append(f"đề {i}: mọi giá trị phải là chuỗi")
            continue
        if r["topic"] not in TOPICS:
            problems.append(f"đề {r['id']}: topic {r['topic']!r} không hợp lệ")
        if r["grade_level"] not in GRADES:
            problems.append(f"đề {r['id']}: grade_level {r['grade_level']!r} không hợp lệ")
        p = r["prompt"]
        if not p.strip():
            problems.append(f"đề {r['id']}: prompt rỗng")
        elif not (cfg.PROMPT_MIN_CHARS <= len(p) <= cfg.MAX_PROMPT_CHARS):
            problems.append(f"đề {r['id']}: prompt dài {len(p)} ký tự, cần {cfg.PROMPT_MIN_CHARS}-{cfg.MAX_PROMPT_CHARS}")
        if re.search(r"</?de_bai>", p, re.I):
            problems.append(f"đề {r['id']}: prompt chứa thẻ <de_bai>")
    well_formed = [r for r in records if set(r) == KEYS and all(isinstance(r[k], str) for k in KEYS)]
    ids = [r["id"] for r in well_formed]
    dup_ids = sorted(k for k, c in Counter(ids).items() if c > 1)
    if dup_ids:
        problems.append(f"id trùng: {dup_ids}")
    if set(ids) != set(EXPECTED_IDS):
        problems.append(f"id phải là dev_01..dev_30; thiếu {sorted(set(EXPECTED_IDS) - set(ids))[:5]}, "
                        f"lạ {sorted(set(ids) - set(EXPECTED_IDS))[:5]}")
    norm = Counter(normalize_prompt(r["prompt"]) for r in well_formed)
    dups = [k[:40] for k, c in norm.items() if c > 1]
    if dups:
        problems.append(f"prompt trùng nhau sau chuẩn hóa: {dups}")
    cells = Counter((r["topic"], r["grade_level"]) for r in well_formed)
    for topic, row in EXPECTED_MATRIX.items():
        got = tuple(cells.get((topic, g), 0) for g in GRADES)
        if got != row:
            problems.append(f"ma trận {topic}: cần {row} (8-9/10-12/advanced), có {got}")
    return problems


def load_dev_prompts(path: Optional[Path] = None) -> list[dict]:
    """Nạp và kiểm tra; dừng với lỗi RÕ nếu thiếu file hoặc sai cấu trúc (script chạy 30 đề dùng hàm này)."""
    path = Path(path) if path else cfg.DEV_PROMPTS_PATH
    if not path.is_file():
        raise DevPromptsError(
            f"Thiếu file {path}. Bộ 30 đề dev do Điều phối soạn và chủ dự án duyệt; Worker không tự viết đề. "
            "Hãy đặt file vào eval/dev_prompts.jsonl rồi chạy lại.")
    records, problems = parse_bytes(path.read_bytes())
    problems += validate_records(records)
    if problems:
        raise DevPromptsError(f"{path.name} không hợp lệ:\n- " + "\n- ".join(problems))
    return records
