"""Hợp đồng tệp giữa ĐIỀU PHỐI (bên giữ khóa) và CONTAINER SANDBOX (ADR-030). Thuần Python, chỉ dùng thư viện chuẩn.

Thư mục tạm DUY NHẤT được mount vào container là `workdir` (trong container: /work). Bố cục:
    job.json            điều phối ghi trước khi chạy: mô tả việc cần làm (xem validate_job)
    scene.py            (mode "code") mã cảnh do LLM sinh
    result.json         container ghi khi xong (child ghi, nhưng mã LLM chạy cùng tiến trình nên KHÔNG đáng tin)
    output/scene.mp4    video đầu ra
    media/              thư mục làm việc của Manim

QUY TẮC AN TOÀN: mọi thứ điều phối đọc từ workdir sau khi container chạy đều là DỮ LIỆU KHÔNG ĐÁNG TIN. Mã LLM chạy
trong container có thể ghi bất kỳ tệp nào vào workdir (kể cả symlink trỏ tới đường dẫn tuyệt đối TRÊN MÁY CHỦ khi
điều phối mở nó). Vì vậy điều phối chỉ đọc tệp thường, không đi qua symlink, có giới hạn kích thước, kiểm tra kiểu từng trường.
"""
from __future__ import annotations

import json
import math
import os
import re
import stat
from pathlib import Path
from typing import Any, Optional

from pipeline import config as cfg
from pipeline.sandbox import check_strings_for_tex

JOB_FILE = "job.json"
SCENE_FILE = "scene.py"
RESULT_FILE = "result.json"
OUTPUT_DIR = "output"
VIDEO_FILE = "scene.mp4"
VIDEO_REL = f"{OUTPUT_DIR}/{VIDEO_FILE}"
MEDIA_DIR = "media"
JOB_VERSION = 1

MODES = ("code", "template", "smoke")
MAX_JOB_BYTES = 64 * 1024
MIN_DURATION_S, MAX_DURATION_S = 1.0, 90.0
_CLASS_RE = re.compile(r"^Scene_[1-5]$")
_PARAM_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
RESERVED_PARAM_KEYS = frozenset({"duration", "renderer", "camera_class", "always_update_mobjects", "random_seed",
                                 "skip_animations"})          # do điều phối hoặc Manim đặt, params không được đè
_TEMPLATE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,63}$")
MAX_ERROR_TEXT = 4000
MAX_LIST_ITEMS = 200


class SandboxIOError(ValueError):
    """Job hoặc kết quả không hợp lệ. Thông điệp tiếng Việt."""


class UnsafeFileError(SandboxIOError):
    """Tệp trong workdir không an toàn để đọc (symlink, không phải tệp thường, quá lớn...)."""


# --------------------------------------------------------------------------
# Job (điều phối ghi, child đọc; cả hai đều kiểm)
# --------------------------------------------------------------------------
def _number(name: str, v: Any, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
        raise SandboxIOError(f"{name} phải là số hữu hạn")
    if not lo <= float(v) <= hi:
        raise SandboxIOError(f"{name} phải trong khoảng {lo:g} đến {hi:g}")
    return float(v)


def validate_job(obj: Any) -> dict:
    """Kiểm job.json; trả bản chuẩn hóa (chỉ giữ các khóa đã biết)."""
    if not isinstance(obj, dict):
        raise SandboxIOError("job phải là JSON object")
    extra = set(obj) - {"version", "mode", "quality", "duration", "class_name", "template", "params"}
    if extra:
        raise SandboxIOError(f"job có khóa lạ: {sorted(extra)}")
    if obj.get("version") != JOB_VERSION:
        raise SandboxIOError(f"job.version phải là {JOB_VERSION}")
    mode = obj.get("mode")
    if mode not in MODES:
        raise SandboxIOError(f"mode phải là một trong {MODES}")
    quality = obj.get("quality")
    if quality not in cfg.QUALITY:
        raise SandboxIOError(f"quality phải là một trong {sorted(cfg.QUALITY)}")
    job: dict = {"version": JOB_VERSION, "mode": mode, "quality": quality,
                 "duration": _number("duration", obj.get("duration"), MIN_DURATION_S, MAX_DURATION_S)}
    if mode == "code":
        cn = obj.get("class_name")
        if not isinstance(cn, str) or not _CLASS_RE.fullmatch(cn):
            raise SandboxIOError("class_name phải có dạng Scene_N (N = 1..5)")
        job["class_name"] = cn
    elif mode == "template":
        t = obj.get("template")
        if not isinstance(t, str) or not _TEMPLATE_RE.fullmatch(t):
            raise SandboxIOError("template phải là tên lớp mẫu hợp lệ")
        params = obj.get("params", {})
        if not isinstance(params, dict):
            raise SandboxIOError("params phải là JSON object")
        for k in params:
            if not isinstance(k, str) or not _PARAM_KEY_RE.fullmatch(k) or k in RESERVED_PARAM_KEYS:
                raise SandboxIOError(f"tên tham số không hợp lệ hoặc bị giữ chỗ: {str(k)[:40]!r}")
        bad = check_strings_for_tex(params)              # ADR-026: chuỗi trong params là DỮ LIỆU lúc chạy
        if bad:
            raise SandboxIOError("params chứa token TeX bị cấm: " + "; ".join(bad[:3]))
        job["template"], job["params"] = t, params
    return job


def write_job(workdir: Path, job: dict, source: Optional[str] = None) -> None:
    """Điều phối ghi job.json (và scene.py cho mode code) vào workdir MỚI TẠO."""
    job = validate_job(job)
    if job["mode"] == "code":
        if source is None:
            raise SandboxIOError("mode code cần mã nguồn")
        if len(source.encode("utf-8")) > cfg.SANDBOX_MAX_CODE_BYTES * 4:
            raise SandboxIOError("mã nguồn quá lớn")
        _write_text(Path(workdir) / SCENE_FILE, source)
    data = json.dumps(job, ensure_ascii=False)
    if len(data.encode("utf-8")) > MAX_JOB_BYTES:
        raise SandboxIOError("job quá lớn")
    _write_text(Path(workdir) / JOB_FILE, data)


def _write_text(path: Path, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


# --------------------------------------------------------------------------
# Đọc tệp an toàn (tệp trong workdir là dữ liệu không đáng tin)
# --------------------------------------------------------------------------
def _walk_no_symlinks(workdir: Path, rel: str) -> str:
    root = os.path.realpath(str(workdir))
    cur = root
    parts = Path(rel).parts
    if not parts or Path(rel).is_absolute() or ".." in parts:
        raise UnsafeFileError(f"đường dẫn tương đối không hợp lệ: {rel!r}")
    for part in parts:
        cur = os.path.join(cur, part)
        st = os.lstat(cur)                      # FileNotFoundError nếu thiếu: để người gọi xử lý
        if stat.S_ISLNK(st.st_mode):
            raise UnsafeFileError(f"{rel}: có symlink, từ chối đọc")
    if os.path.commonpath([root, os.path.realpath(cur)]) != root:
        raise UnsafeFileError(f"{rel}: nằm ngoài workdir")
    return cur


def _open_regular(workdir: Path, rel: str, max_bytes: int):
    """Mở tệp thường (không symlink) để đọc. Trả (fd, size). Người gọi phải đóng fd."""
    path = _walk_no_symlinks(workdir, rel)
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise UnsafeFileError(f"{rel}: không phải tệp thường")
    if st.st_size > max_bytes:
        raise UnsafeFileError(f"{rel}: quá lớn ({st.st_size} byte, tối đa {max_bytes})")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    try:
        fst = os.fstat(fd)
        if (fst.st_ino, fst.st_dev) != (st.st_ino, st.st_dev) or not stat.S_ISREG(fst.st_mode):
            raise UnsafeFileError(f"{rel}: tệp bị đổi trong lúc mở")
    except BaseException:
        os.close(fd)
        raise
    return fd, fst.st_size


def read_bytes_safe(workdir: Path, rel: str, max_bytes: int) -> bytes:
    fd, _ = _open_regular(workdir, rel, max_bytes)
    try:
        chunks, total = [], 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise UnsafeFileError(f"{rel}: lớn hơn {max_bytes} byte")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def read_text_safe(workdir: Path, rel: str, max_bytes: int) -> str:
    try:
        return read_bytes_safe(workdir, rel, max_bytes).decode("utf-8")
    except UnicodeDecodeError:
        raise UnsafeFileError(f"{rel}: không phải UTF-8") from None


def copy_file_safe(workdir: Path, rel: str, dest: Path, max_bytes: int) -> int:
    """Sao chép tệp thường (không symlink) từ workdir ra ngoài, có giới hạn. Trả số byte đã chép."""
    fd, _ = _open_regular(workdir, rel, max_bytes)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    try:
        with open(dest, "wb") as out:
            while True:
                chunk = os.read(fd, 1 << 20)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise UnsafeFileError(f"{rel}: lớn hơn {max_bytes} byte")
                out.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    finally:
        os.close(fd)
    return total


def read_job(workdir: Path) -> dict:
    """Child đọc job.json."""
    try:
        obj = json.loads(read_text_safe(workdir, JOB_FILE, MAX_JOB_BYTES))
    except json.JSONDecodeError as e:
        raise SandboxIOError(f"job.json không phải JSON ({e.msg})") from None
    return validate_job(obj)


def dir_usage_bytes(path, *, max_entries: int = 50000) -> Optional[int]:
    """Dung lượng đĩa đang dùng của một thư mục (tổng st_blocks*512 khi có, nếu không thì st_size), KHÔNG đi theo symlink.
    None nếu có quá max_entries mục (để chặn việc duyệt vô hạn) hoặc thư mục gốc không đọc được."""
    total, seen, stack = 0, 0, [str(path)]
    first = True
    while stack:
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            if first:
                return None
            continue
        first = False
        with it:
            for e in it:
                seen += 1
                if seen > max_entries:
                    return None
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                blocks = getattr(st, "st_blocks", None)
                total += blocks * 512 if blocks is not None else st.st_size
                if e.is_dir(follow_symlinks=False):
                    stack.append(e.path)
    return total


# --------------------------------------------------------------------------
# Result (child ghi, điều phối đọc và coi là KHÔNG đáng tin)
# --------------------------------------------------------------------------
def _clip(s: Any, n: int = MAX_ERROR_TEXT) -> Optional[str]:
    if s is None:
        return None
    s = s if isinstance(s, str) else str(s)
    return s if len(s) <= n else s[:n] + "…[cắt]"


def normalize_result(obj: Any) -> dict:
    """Chuẩn hóa result.json: kiểm kiểu từng trường, cắt độ dài, bỏ khóa lạ. Ném SandboxIOError nếu sai hình dạng."""
    from pipeline import errors  # nhập muộn: errors chỉ cần khi điều phối đọc

    if not isinstance(obj, dict):
        raise SandboxIOError("result phải là JSON object")

    def num(key: str, default: float = 0.0) -> float:
        v = obj.get(key, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
            raise SandboxIOError(f"result.{key} phải là số hữu hạn")
        return float(v)

    if not isinstance(obj.get("ok"), bool):
        raise SandboxIOError("result.ok phải là true/false")
    ec = obj.get("error_class")
    if ec is not None and ec not in errors.ALL_CLASSES:
        raise SandboxIOError("result.error_class không thuộc danh sách phân loại")
    def as_list(key: str) -> list:
        v = obj.get(key) or []
        if not isinstance(v, list):
            raise SandboxIOError(f"result.{key} phải là danh sách")
        return v[:MAX_LIST_ITEMS]

    drift = []
    for item in as_list("drift"):
        if (isinstance(item, (list, tuple)) and len(item) == 2 and isinstance(item[0], str)
                and not isinstance(item[1], bool) and isinstance(item[1], (int, float)) and math.isfinite(float(item[1]))):
            drift.append([_clip(item[0], 80), round(float(item[1]), 3)])
        else:
            raise SandboxIOError("result.drift có phần tử sai hình dạng")
    bounds = []
    for item in as_list("bounds_violations"):
        if (isinstance(item, dict) and isinstance(item.get("kind"), str)
                and all(isinstance(item.get(k), (int, float)) and not isinstance(item.get(k), bool)
                        and math.isfinite(float(item[k])) for k in ("t", "overflow"))):
            bounds.append({"t": round(float(item["t"]), 3), "kind": _clip(item["kind"], 80),
                           "overflow": round(float(item["overflow"]), 3)})
        else:
            raise SandboxIOError("result.bounds_violations có phần tử sai hình dạng")
    violations = [_clip(v, 300) for v in as_list("violations") if isinstance(v, str)]
    to = obj.get("timing_overflow", False)
    if not isinstance(to, bool):
        raise SandboxIOError("result.timing_overflow phải là true/false")

    def opt_int(key: str) -> Optional[int]:
        v = obj.get(key)
        if v is None:
            return None
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= (1 << 50):
            raise SandboxIOError(f"result.{key} phải là số nguyên không âm hoặc null")
        return v

    return {"ok": obj["ok"], "error_class": ec, "error_text": _clip(obj.get("error_text")),
            "render_s": num("render_s"), "video_s": num("video_s"), "target_duration": num("target_duration"),
            "timing_overflow": to, "drift": drift, "bounds_violations": bounds, "violations": violations,
            "wall_s": num("wall_s"), "peak_memory_bytes": opt_int("peak_memory_bytes"), "peak_pids": opt_int("peak_pids"),
            "workdir_bytes": opt_int("workdir_bytes")}


def write_result(workdir: Path, result: dict) -> None:
    """Child ghi result.json (nguyên tử: ghi tệp tạm rồi đổi tên)."""
    data = {"version": JOB_VERSION, **result}
    blob = json.dumps(data, ensure_ascii=False)
    tmp = Path(workdir) / (RESULT_FILE + ".tmp")
    _write_text(tmp, blob)
    os.replace(tmp, Path(workdir) / RESULT_FILE)


def read_result(workdir: Path) -> Optional[dict]:
    """Điều phối đọc result.json. None nếu không có tệp. Ném SandboxIOError/UnsafeFileError nếu tệp có nhưng không tin được."""
    try:
        text = read_text_safe(workdir, RESULT_FILE, cfg.SANDBOX_MAX_RESULT_BYTES)
    except FileNotFoundError:
        return None
    try:
        obj = json.loads(text)
    except (json.JSONDecodeError, RecursionError):
        raise SandboxIOError("result.json không phải JSON hợp lệ") from None
    return normalize_result(obj)
