"""Điểm vào BÊN TRONG container sandbox (ADR-030): đọc job.json trong /work, render một cảnh Manim, ghi result.json.

Chạy:  python -m pipeline.sandbox_child /work
Tiến trình này KHÔNG có khóa API, không có mạng, chạy bằng người dùng không đặc quyền, chỉ thấy thư mục /work
(xem sandbox_run.build_container_spec). Đây là NƠI DUY NHẤT mã do LLM sinh được thực thi (exec), và chỉ sau khi đã qua
kiểm tĩnh sandbox.check_code. Kiểm tĩnh KHÔNG phải ranh giới bảo mật (ADR-026): ranh giới là container.

Mã thoát: 0 render xong; 1 render lỗi (traceback ra stderr, error_class trong result.json); 2 job hoặc kiểm tĩnh không đạt.
Mã LLM chạy cùng tiến trình nên result.json do tiến trình này ghi vẫn có thể bị giả mạo: điều phối phải coi nó là dữ liệu
không đáng tin (sandbox_io.read_result kiểm kỹ).
"""
from __future__ import annotations

import functools
import os
import shutil
import signal
import sys
import time
import traceback
from pathlib import Path
from typing import Optional

from pipeline import config as cfg
from pipeline import errors
from pipeline import sandbox_io as sio
from pipeline.sandbox import CheckResult, check_code
from pipeline.scene_lib import catalog

EXIT_OK, EXIT_RENDER_FAILED, EXIT_BAD_JOB = 0, 1, 2


class _StaticViolation(Exception):
    def __init__(self, result: CheckResult) -> None:
        super().__init__(result.evidence())
        self.result = result


def _read_int_file(path: str) -> Optional[int]:
    try:
        with open(path, encoding="ascii") as f:
            text = f.read(64).strip()
    except (OSError, UnicodeDecodeError):
        return None
    return int(text) if text.isdigit() else None          # "max" hoặc rác -> None


def read_cgroup_peaks(root: str = "/sys/fs/cgroup") -> dict:
    """Đỉnh RAM và số tiến trình của CONTAINER (cgroup của chính nó) từ lúc khởi động đến giờ.
    cgroup v2: memory.peak (nhân >= 5.19), pids.peak (nhân >= 6.1?); cgroup v1: memory.max_usage_in_bytes.
    Không đọc được thì None (không đoán). memory.peak gồm cả page cache và tmpfs nên có thể cao hơn RAM thật dùng."""
    mem = _read_int_file(os.path.join(root, "memory.peak"))
    if mem is None:
        mem = _read_int_file(os.path.join(root, "memory", "memory.max_usage_in_bytes"))
    return {"peak_memory_bytes": mem, "peak_pids": _read_int_file(os.path.join(root, "pids.peak"))}


def _empty_result(target: float) -> dict:
    return {"ok": False, "error_class": None, "error_text": None, "render_s": 0.0, "video_s": 0.0,
            "target_duration": float(target), "timing_overflow": False, "drift": [], "bounds_violations": [],
            "violations": [], "wall_s": 0.0, "peak_memory_bytes": None, "peak_pids": None, "workdir_bytes": None}


def _stamp(result: dict, started: float, workdir: Optional[Path] = None) -> dict:
    """Gắn thời gian tường, đỉnh tài nguyên và dung lượng thư mục tạm vào result (cả khi thành công lẫn thất bại).
    workdir_bytes chỉ để ĐO (số liệu chọn trần dung lượng, xem ESC-G2-4); chưa có cơ chế chặn."""
    result["wall_s"] = round(time.perf_counter() - started, 3)
    result.update(read_cgroup_peaks())
    result["workdir_bytes"] = sio.dir_usage_bytes(workdir) if workdir is not None else None
    return result


def _fail(workdir: Path, error_class: str, text: str, *, target: float = 0.0, violations=(), exit_code: int,
          started: Optional[float] = None) -> int:
    r = _empty_result(target)
    r.update(error_class=error_class, error_text=text, violations=[str(v) for v in violations])
    sio.write_result(workdir, _stamp(r, started if started is not None else time.perf_counter(), workdir))
    return exit_code


def _ensure_home() -> None:
    home = os.environ.get("HOME")
    if home:
        try:
            os.makedirs(home, exist_ok=True)       # HOME nằm trên tmpfs; Manim/TeX/fontconfig cần ghi cache ở đó
        except OSError:
            pass


def _install_scene_lib_alias() -> None:
    """Mã LLM viết `from scene_lib import *` (CODEGEN luật 1); trong repo gói tên là pipeline.scene_lib."""
    import pipeline.scene_lib as scene_lib

    sys.modules["scene_lib"] = scene_lib


def _build_factory(job: dict, workdir: Path):
    mode, dur = job["mode"], job["duration"]
    if mode == "smoke":
        from pipeline.smoke import SmokeScene

        return functools.partial(SmokeScene, duration=dur)
    if mode == "template":
        from pipeline.scene_lib.templates import TEMPLATES_BY_NAME

        return functools.partial(TEMPLATES_BY_NAME[job["template"]], duration=dur, **job["params"])
    # mode "code"
    source = sio.read_text_safe(workdir, sio.SCENE_FILE, cfg.SANDBOX_MAX_CODE_BYTES * 4)
    checked = check_code(source, job["class_name"])
    if not checked.ok:
        raise _StaticViolation(checked)
    _install_scene_lib_alias()
    namespace: dict = {"__name__": "scene_module"}
    exec(compile(source, "scene.py", "exec"), namespace)   # noqa: S102 - NƠI DUY NHẤT chạy mã LLM, trong container
    cls = namespace.get(job["class_name"])
    if not isinstance(cls, type):
        raise RuntimeError(f"mã không định nghĩa lớp {job['class_name']}")
    return functools.partial(cls, duration=dur)


def _run_render(job: dict, workdir: Path) -> dict:
    from pipeline import media
    from pipeline.render import render_scene

    factory = _build_factory(job, workdir)
    res = render_scene(factory, job["quality"], workdir / sio.MEDIA_DIR, "scene")
    out_dir = workdir / sio.OUTPUT_DIR
    out_dir.mkdir(exist_ok=True)
    final = out_dir / sio.VIDEO_FILE
    shutil.copyfile(res.path, final)
    video_s = media.probe_duration(final)
    scene = res.scene
    drift = [[str(lbl), float(d)] for lbl, d in getattr(scene, "drift", [])]
    bounds = [{"t": float(v.t), "kind": str(v.kind), "overflow": float(v.overflow)}
              for v in getattr(scene, "bounds_violations", [])]
    timing = bool(drift) or video_s > job["duration"] + cfg.SYNC_TOLERANCE_S
    r = _empty_result(job["duration"])
    r.update(ok=True, render_s=round(float(res.render_s), 3), video_s=round(video_s, 3),
             timing_overflow=timing, drift=drift, bounds_violations=bounds)
    return r


def main(argv: Optional[list[str]] = None, *, install_alarm: bool = True) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    workdir = Path(args[0] if args else cfg.SANDBOX_WORKDIR)
    started = time.perf_counter()
    if install_alarm and hasattr(signal, "alarm"):
        signal.alarm(int(cfg.SANDBOX_TIMEOUT_S))     # lưới an toàn; điều phối có hạn giờ riêng và là hạn chính thức
    try:
        job = sio.read_job(workdir)
    except (sio.SandboxIOError, OSError) as e:
        return _fail(workdir, errors.OTHER, f"job không hợp lệ: {e}", exit_code=EXIT_BAD_JOB, started=started)
    target = job["duration"]
    if job["mode"] == "template" and job["template"] not in {t["id"] for t in catalog.load_catalog()}:
        return _fail(workdir, errors.OTHER, f"không có mẫu cảnh {job['template']!r}", target=target,
                     exit_code=EXIT_BAD_JOB, started=started)
    _ensure_home()
    try:
        result = _run_render(job, workdir)
    except _StaticViolation as v:
        return _fail(workdir, v.result.error_class or errors.AST_VIOLATION, v.result.evidence(), target=target,
                     violations=v.result.violations, exit_code=EXIT_BAD_JOB, started=started)
    except Exception:  # noqa: BLE001 - mọi lỗi render đều phải phân loại và báo lại
        tb = traceback.format_exc()
        print(tb, file=sys.stderr, flush=True)
        return _fail(workdir, errors.classify(tb, returncode=1), errors.evidence_tail(tb), target=target,
                     exit_code=EXIT_RENDER_FAILED, started=started)
    sio.write_result(workdir, _stamp(result, started, workdir))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
