"""Chạy mã do LLM sinh trong CONTAINER RIÊNG (ADR-030), phía ĐIỀU PHỐI (bên giữ ANTHROPIC_API_KEY).

Vì sao container riêng: chỉ lọc biến môi trường của tiến trình con là chưa đủ, tiến trình con cùng người dùng có thể
đọc /proc/<ppid>/environ. Container riêng có không gian PID riêng, môi trường riêng (do ta liệt kê từng biến), không
mạng, không đặc quyền, RAM/số tiến trình/kích thước tệp bị chặn, và chỉ thấy MỘT thư mục tạm.

Ba phần:
  1. build_container_spec / to_cli_args : dựng lệnh `docker run` (một nguồn duy nhất; script PowerShell cũng lấy lệnh từ đây).
  2. run_job                            : tạo thư mục tạm, ghi job, chạy container có hạn giờ, đọc kết quả KHÔNG ĐÁNG TIN.
  3. CLI (python -m pipeline.sandbox_run): print-args, prepare-demo, inspect-result (dùng cho script kiểm cách ly).

Trạng thái: phần dựng lệnh và cách ly đã có log (test_isolation.log, phiên 2). Hai cách khởi chạy container:
  * docker CLI (run_job mặc định, cần lệnh `docker` ở nơi chạy điều phối; image toan-pipeline KHÔNG có docker CLI);
  * Docker Engine API qua unix socket (sandbox_engine.py, phương án B của REPLY ESC-G2-3): CHƯA KIỂM CHỨNG trong Docker thật.
Quy tắc cho phương án B: socket chỉ gắn vào container ĐIỀU PHỐI, không bao giờ vào container sandbox; mọi tham số container
chỉ đến từ mẫu cố định (ContainerSpec) với tên, image, lệnh, đường dẫn đã kiểm bằng regex.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

from pipeline import config as cfg
from pipeline import errors
from pipeline import sandbox_io as sio


class SandboxConfigError(ValueError):
    """Cấu hình container không an toàn hoặc không hợp lệ (lỗi lập trình, không phải lỗi của mã LLM)."""


class SandboxInfraError(RuntimeError):
    """Không chạy được container (docker thiếu/hỏng, image thiếu). KHÔNG phải lỗi của mã LLM: không đưa vào vòng Repair."""


# --------------------------------------------------------------------------
# 1. Dựng lệnh docker
# --------------------------------------------------------------------------
# Môi trường container là DANH SÁCH CHO PHÉP: mỗi biến phải được liệt kê ở đây; biến khác bị từ chối.
ALLOWED_ENV_NAMES = frozenset({
    "HOME", "PYTHONPATH", "PYTHONSAFEPATH", "PYTHONDONTWRITEBYTECODE", "PYTHONUNBUFFERED",
    "LANG", "LC_ALL", "openin_any", "openout_any",
})
_SECRET_NAME_RE = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|ANTHROPIC|SUPABASE|MODAL|WORKER)", re.I)
_SECRET_VALUE_RE = re.compile(r"(sk-ant-|eyJhbGci|service_role)", re.I)
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
_IMAGE_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}(?:/[a-z0-9][a-z0-9._-]{0,62}){0,3}"
                       r"(?::[A-Za-z0-9_][A-Za-z0-9._-]{0,127})?$")
_CMD_ARG_RE = re.compile(r"^[A-Za-z0-9_./:=,@+-]{1,200}$")
ALLOWED_COMMAND_MODULES = ("pipeline.sandbox_child", "pipeline.sandbox_probe")


def validate_command(command: Sequence[str]) -> None:
    """Lệnh chạy trong container: rỗng (chỉ in đối số) hoặc `python -m <module cho phép> [đối số an toàn]`."""
    if not command:
        return
    if len(command) < 3 or tuple(command[:2]) != ("python", "-m") or command[2] not in ALLOWED_COMMAND_MODULES:
        raise SandboxConfigError(f"lệnh container không nằm trong mẫu cho phép: {list(command)[:4]}")
    for a in command[3:]:
        if not isinstance(a, str) or not _CMD_ARG_RE.fullmatch(a):
            raise SandboxConfigError(f"đối số lệnh container chứa ký tự không cho phép: {str(a)[:40]!r}")


def join_host_path(host_root: str, name: str) -> str:
    """Nối đường dẫn thư mục tạm TRÊN MÁY CHỦ DOCKER. Tiến trình điều phối chạy Linux nhưng máy chủ có thể là Windows:
    nếu host_root có dấu gạch chéo ngược thì dùng gạch chéo ngược, ngược lại dùng '/'."""
    sep = "\\" if "\\" in host_root else "/"
    return host_root.rstrip("/\\") + sep + name


def assert_env_allowed(env: dict) -> None:
    for k, v in env.items():
        if k not in ALLOWED_ENV_NAMES:
            raise SandboxConfigError(f"biến môi trường {k!r} không có trong danh sách cho phép của sandbox")
        if _SECRET_NAME_RE.search(k) or _SECRET_VALUE_RE.search(str(v)):
            raise SandboxConfigError(f"biến môi trường {k!r} trông như khóa bí mật")


@dataclass(frozen=True)
class ContainerSpec:
    image: str
    name: str
    host_workdir: str                       # đường dẫn thư mục tạm TRÊN MÁY CHỦ DOCKER (với Docker Desktop: đường dẫn Windows)
    env: dict = field(default_factory=dict)
    command: tuple = ()
    memory_mb: int = cfg.SANDBOX_MEMORY_MB
    pids_limit: int = cfg.SANDBOX_PIDS_LIMIT
    cpus: float = cfg.SANDBOX_CPUS
    fsize_bytes: int = cfg.SANDBOX_FSIZE_BYTES
    tmpfs_mb: int = cfg.SANDBOX_TMPFS_MB
    user: str = cfg.SANDBOX_USER
    read_only: bool = True
    labels: dict = field(default_factory=lambda: {cfg.SANDBOX_LABEL: "1"})


def default_env(*, tex_openin: str = cfg.SANDBOX_TEX_OPENIN, tex_openout: str = cfg.SANDBOX_TEX_OPENOUT) -> dict:
    for v in (tex_openin, tex_openout):
        if v not in ("p", "r", "a"):
            raise SandboxConfigError("openin_any/openout_any chỉ nhận a, r hoặc p")
    return {
        "HOME": "/tmp/home",                 # tmpfs; TeX và fontconfig ghi cache ở đây
        "PYTHONPATH": "/app",
        "PYTHONSAFEPATH": "1",               # không thêm thư mục hiện hành (/work) vào sys.path
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
        "openin_any": tex_openin, "openout_any": tex_openout,   # ADR-026; openin mặc định "a" (REPLY ESC-G2-3 câu 5)
    }


def build_container_spec(host_workdir: str, name: str, *, image: str = cfg.SANDBOX_IMAGE, command: Sequence[str] = (),
                         tex_openin: str = cfg.SANDBOX_TEX_OPENIN, tex_openout: str = cfg.SANDBOX_TEX_OPENOUT,
                         **limits) -> ContainerSpec:
    if not _NAME_RE.fullmatch(name):
        raise SandboxConfigError(f"tên container không hợp lệ: {name!r}")
    if not isinstance(image, str) or not _IMAGE_RE.fullmatch(image):
        raise SandboxConfigError(f"tên image không hợp lệ: {str(image)[:60]!r}")
    validate_command(command)
    if (not host_workdir or any(c in host_workdir for c in ",\n\r\0\"'") or ".." in re.split(r"[\\/]", host_workdir)):
        raise SandboxConfigError("host_workdir rỗng hoặc chứa ký tự/thành phần không cho phép (dấu phẩy, nháy, xuống dòng, ..)")
    env = default_env(tex_openin=tex_openin, tex_openout=tex_openout)
    assert_env_allowed(env)
    spec = ContainerSpec(image=image, name=name, host_workdir=host_workdir, env=env, command=tuple(command), **limits)
    for field_name in ("memory_mb", "pids_limit", "fsize_bytes", "tmpfs_mb"):
        if not isinstance(getattr(spec, field_name), int) or getattr(spec, field_name) <= 0:
            raise SandboxConfigError(f"{field_name} phải là số nguyên dương")
    if not spec.user or spec.user.split(":")[0] in ("0", "root"):
        raise SandboxConfigError("container sandbox không được chạy bằng root")
    return spec


def to_cli_args(spec: ContainerSpec) -> list[str]:
    """Đối số của `docker run` (bắt đầu bằng "run"), gồm cả image và lệnh nếu spec có lệnh."""
    mem = f"{spec.memory_mb}m"
    args = [
        "run", "--rm", "--init", "--pull", "never",
        "--name", spec.name,
        "--network", "none",                                  # không mạng
        "--user", spec.user,                                  # không đặc quyền
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true",
        "--memory", mem, "--memory-swap", mem,                # chặn RAM; swap bằng RAM nghĩa là không dùng thêm swap
        "--pids-limit", str(spec.pids_limit),
        "--cpus", f"{spec.cpus:g}",
        "--ulimit", f"fsize={spec.fsize_bytes}:{spec.fsize_bytes}",
        "--ulimit", "core=0:0",
        "--tmpfs", f"/tmp:rw,nosuid,nodev,size={spec.tmpfs_mb}m",
        "--workdir", cfg.SANDBOX_WORKDIR,
        "--mount", f"type=bind,source={spec.host_workdir},target={cfg.SANDBOX_WORKDIR}",   # MỘT mount duy nhất
    ]
    if spec.read_only:
        args.append("--read-only")
    for k, v in sorted(spec.labels.items()):
        args += ["--label", f"{k}={v}"]
    assert_env_allowed(spec.env)
    for k, v in sorted(spec.env.items()):
        args += ["-e", f"{k}={v}"]
    args.append(spec.image)
    args += list(spec.command)
    return args


# --------------------------------------------------------------------------
# 2. Chạy một việc trong container
# --------------------------------------------------------------------------
def create_workdir(root: Path) -> Path:
    """Thư mục tạm mới cho MỘT lần chạy. chmod 0777 để người dùng 10001 trong container ghi được
    (trên Docker Desktop/Windows bước này vô hại; trên Linux nhiều người dùng cần cách khác, xem ESC-G2-3)."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    d = Path(tempfile.mkdtemp(prefix="job_", dir=str(root)))
    try:
        os.chmod(d, 0o777)
    except OSError:
        pass                  # một số bind mount (Docker Desktop/Windows) không cho chmod; thư mục đã đủ quyền sẵn
    return d


class _TailReader(threading.Thread):
    """Đọc luồng và chỉ giữ phần đuôi (bộ nhớ bị chặn dù mã LLM in hàng gigabyte)."""

    def __init__(self, stream, max_bytes: int) -> None:
        super().__init__(daemon=True)
        self.stream, self.max_bytes, self.buf = stream, max_bytes, bytearray()

    def run(self) -> None:
        try:
            while True:
                chunk = self.stream.read1(65536) if hasattr(self.stream, "read1") else self.stream.read(65536)
                if not chunk:
                    break
                self.buf += chunk
                if len(self.buf) > self.max_bytes:
                    del self.buf[: len(self.buf) - self.max_bytes]
        except (OSError, ValueError):
            pass

    def text(self) -> str:
        return bytes(self.buf).decode("utf-8", "replace")


@dataclass
class SandboxRun:
    ok: bool
    error_class: Optional[str]
    returncode: Optional[int]
    timed_out: bool
    wall_s: float
    stderr_tail: str
    stdout_tail: str
    result: Optional[dict]               # đã chuẩn hóa nhưng KHÔNG ĐÁNG TIN
    video_path: Optional[Path]           # bản sao đã kiểm; chỉ có khi ok hoặc timing_overflow
    container_name: str
    note: str = ""

    @property
    def evidence(self) -> str:
        """Bằng chứng đưa cho REPAIR: 40 dòng cuối của stderr (hoặc lỗi từ result)."""
        text = errors.evidence_tail(self.stderr_tail)
        if not text and self.result and self.result.get("error_text"):
            text = errors.evidence_tail(self.result["error_text"])
        return text


def kill_container(name: str, *, run: Callable = subprocess.run, docker: str = "docker") -> None:
    for cmd in ([docker, "kill", name], [docker, "rm", "-f", name]):
        try:
            run(cmd, capture_output=True, timeout=30)
        except Exception:  # noqa: BLE001 - dọn dẹp tận lực
            pass


def cleanup_orphans(*, run: Callable = subprocess.run, docker: str = "docker") -> int:
    """Xóa mọi container còn sót có nhãn sandbox (khi điều phối sập giữa chừng). Trả số container đã xóa."""
    try:
        out = run([docker, "ps", "-aq", "--filter", f"label={cfg.SANDBOX_LABEL}=1"], capture_output=True, text=True,
                  timeout=30).stdout.split()
    except Exception:  # noqa: BLE001
        return 0
    if out:
        run([docker, "rm", "-f", *out], capture_output=True, timeout=60)
    return len(out)


@dataclass
class ContainerOutcome:
    """Kết quả chạy một container, KHÔNG phụ thuộc cách khởi chạy (docker CLI hay Engine API)."""
    returncode: Optional[int]
    timed_out: bool
    stdout_tail: str
    stderr_tail: str
    wall_s: float
    oom_killed: bool = False


Backend = Callable[["ContainerSpec", float], ContainerOutcome]


def _run_via_cli(spec: ContainerSpec, timeout_s: float, *, docker: str = "docker", popen: Callable = subprocess.Popen,
                 run: Callable = subprocess.run) -> ContainerOutcome:
    """Khởi chạy bằng `docker run` (cần docker CLI ở nơi chạy điều phối)."""
    argv = [docker, *to_cli_args(spec)]
    t0 = time.monotonic()
    try:
        proc = popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        raise SandboxInfraError(f"không tìm thấy lệnh {docker!r}; cần docker CLI ở nơi chạy điều phối") from None
    out_r = _TailReader(proc.stdout, cfg.SANDBOX_OUTPUT_TAIL_BYTES)
    err_r = _TailReader(proc.stderr, cfg.SANDBOX_OUTPUT_TAIL_BYTES)
    out_r.start()
    err_r.start()
    timed_out = False
    try:
        proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_container(spec.name, run=run, docker=docker)    # giết CONTAINER: giết tiến trình CLI không dừng được container
        proc.kill()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            pass
    out_r.join(timeout=5)
    err_r.join(timeout=5)
    wall = time.monotonic() - t0
    kill_container(spec.name, run=run, docker=docker)        # đảm bảo container đã chết trước khi đọc thư mục (chống đua)
    return ContainerOutcome(proc.returncode, timed_out, out_r.text(), err_r.text(), wall)


def run_job(job: dict, source: Optional[str] = None, *, root: Path, dest_video: Optional[Path] = None,
            host_root: Optional[str] = None, image: str = cfg.SANDBOX_IMAGE, timeout_s: float = cfg.SANDBOX_TIMEOUT_S,
            docker: str = "docker", popen: Callable = subprocess.Popen, run: Callable = subprocess.run,
            backend: Optional[Backend] = None, keep_workdir: bool = False, **limits) -> SandboxRun:
    """Chạy một job (xem sandbox_io.validate_job) trong container sandbox.

    root       : thư mục (nhìn từ tiến trình điều phối) chứa các thư mục tạm.
    host_root  : cùng thư mục đó nhìn từ MÁY CHỦ DOCKER; mặc định bằng root (đúng khi điều phối chạy trực tiếp trên máy chủ).
                 Nếu điều phối chạy trong container thì hai đường dẫn khác nhau (phương án B của REPLY ESC-G2-3).
    dest_video : nếu có, video đầu ra được sao chép tới đây (qua bộ đọc an toàn).
    backend    : hàm (ContainerSpec, timeout_s) -> ContainerOutcome. Mặc định dùng docker CLI (docker, popen, run);
                 sandbox_engine.make_backend() cung cấp bản dùng Docker Engine API qua unix socket.
    Ném SandboxInfraError nếu không chạy được container.
    """
    job = sio.validate_job(job)
    workdir = create_workdir(root)
    try:
        sio.write_job(workdir, job, source)
        host_dir = join_host_path(host_root, workdir.name) if host_root else str(workdir.resolve())
        name = f"toan-sbx-{uuid.uuid4().hex[:12]}"
        spec = build_container_spec(host_dir, name, image=image,
                                    command=("python", "-m", "pipeline.sandbox_child", cfg.SANDBOX_WORKDIR), **limits)
        if backend is None:
            outcome = _run_via_cli(spec, timeout_s, docker=docker, popen=popen, run=run)
        else:
            outcome = backend(spec, timeout_s)
        return _finish(workdir, outcome.returncode, outcome.timed_out, outcome.wall_s, outcome.stderr_tail,
                       outcome.stdout_tail, name, dest_video, oom_killed=outcome.oom_killed)
    finally:
        if not keep_workdir:
            _rmtree(workdir)


def _rmtree(path: Path) -> None:
    import shutil

    shutil.rmtree(path, ignore_errors=True)


def _finish(workdir: Path, rc: Optional[int], timed_out: bool, wall: float, stderr_tail: str, stdout_tail: str,
            name: str, dest_video: Optional[Path], oom_killed: bool = False) -> SandboxRun:
    result, note = None, ""
    try:
        result = sio.read_result(workdir)
    except (sio.SandboxIOError, OSError) as e:
        note = f"result.json không tin được: {e}"
    if result is None and not timed_out and rc in (125, 126, 127):
        # 125 = docker daemon lỗi, 126/127 = không chạy được lệnh trong container, thường do image thiếu hoặc sai
        raise SandboxInfraError(f"docker run thất bại (mã {rc}): " + errors.evidence_tail(stderr_tail, 8))
    video: Optional[Path] = None
    if result and result["ok"] and rc == 0 and dest_video is not None:
        try:
            sio.copy_file_safe(workdir, sio.VIDEO_REL, Path(dest_video), cfg.SANDBOX_MAX_VIDEO_BYTES)
            video = Path(dest_video)
        except (sio.SandboxIOError, OSError) as e:
            note = (note + "; " if note else "") + f"video không tin được: {e}"
            result = {**result, "ok": False}
    ok = bool(result and result["ok"] and rc == 0 and not timed_out and not (result["timing_overflow"]))
    if (dest_video is not None and video is None) and result and result["ok"]:
        ok = False
    error_class: Optional[str] = None
    if not ok:
        if timed_out:
            error_class = errors.TIMEOUT
        elif oom_killed:
            error_class = errors.OOM                          # Docker báo OOMKilled: chắc chắn hơn đoán từ mã thoát 137
        else:
            by_stderr = errors.classify(stderr_tail, returncode=rc)
            claimed = result["error_class"] if result else None
            if result and result["ok"] and result["timing_overflow"] and rc == 0:
                error_class = errors.TIMING_OVERFLOW
            elif by_stderr != errors.OTHER:
                error_class = by_stderr
            elif claimed:
                error_class = claimed
            else:
                error_class = by_stderr
    return SandboxRun(ok=ok, error_class=error_class, returncode=rc, timed_out=timed_out, wall_s=round(wall, 2),
                      stderr_tail=stderr_tail, stdout_tail=stdout_tail, result=result, video_path=video,
                      container_name=name, note=note)


# --------------------------------------------------------------------------
# 3. CLI (dùng cho pipeline/scripts/check_isolation.ps1)
# --------------------------------------------------------------------------
DEMO_SCENE_CODE = '''"""Cảnh thử nghiệm cho sandbox."""
from manim import *
from scene_lib import *


class Scene_1(VnScene):
    def construct(self):
        self.title("Thử nghiệm sandbox")
        eq = MathTex(r"x^2+y^2=z^2", font_size=64)
        hello = self.vn("Học toán thật vui", size=44)
        grp = VGroup(hello, eq).arrange(DOWN, buff=0.6)
        place_right(grp)
        self.play(Write(eq), run_time=1.0)
        self.checkpoint()
        self.play(FadeIn(hello), run_time=0.8)
        self.end_at()
'''
DEMO_TEMPLATE_PARAMS = {"expr": "2*sin(x)", "x_range": [-6, 6], "y_range": [-3, 3], "points": [0, 1.5, 3]}


def demo_job_and_source(kind: str, duration: float = 6.0, quality: str = "480p") -> tuple[dict, Optional[str]]:
    if kind == "code":
        return ({"version": 1, "mode": "code", "quality": quality, "duration": duration, "class_name": "Scene_1"},
                DEMO_SCENE_CODE)
    if kind == "template":
        return ({"version": 1, "mode": "template", "quality": quality, "duration": max(duration, 8.0),
                 "template": "GraphFunction", "params": DEMO_TEMPLATE_PARAMS}, None)
    if kind == "smoke":
        return {"version": 1, "mode": "smoke", "quality": quality, "duration": 4.0}, None
    raise SandboxConfigError("kind phải là code, template hoặc smoke")


def prepare_demo(directory: Path, kind: str, duration: float = 6.0, quality: str = "480p") -> dict:
    job, source = demo_job_and_source(kind, duration, quality)
    sio.write_job(directory, job, source)
    return job


MiB = 1024 * 1024


def _fmt_peaks(r: dict) -> str:
    mem = "không đọc được" if r.get("peak_memory_bytes") is None else f"{r['peak_memory_bytes'] / MiB:.0f} MB"
    pids = "không đọc được" if r.get("peak_pids") is None else str(r["peak_pids"])
    wd = r.get("workdir_bytes")
    wds = "không đo được" if wd is None else f"{wd / MiB:.1f} MB"
    return f"peak_ram={mem} peak_pids={pids} wall_s={r.get('wall_s', 0.0)} workdir={wds}"


def suggest_limits(results: Sequence[dict]) -> dict:
    """ĐỀ XUẤT (không phải kết luận) giá trị tài nguyên từ result.json đã chuẩn hóa của các lần render đã đo.
    RAM = đỉnh x hệ số, làm tròn lên bước 256 MB, tối thiểu 1024 MB; pids = đỉnh x hệ số, bước 64, tối thiểu 128;
    timeout = thời gian tường dài nhất x hệ số, bước 30 s, tối thiểu 120 s. Thiếu số đo thì để None và nói rõ."""
    import math

    ok = [r for r in results if r.get("ok")]
    mem = [r["peak_memory_bytes"] for r in ok if r.get("peak_memory_bytes")]
    pids = [r["peak_pids"] for r in ok if r.get("peak_pids")]
    walls = [r["wall_s"] for r in ok if r.get("wall_s")]
    out: dict = {"samples": len(ok), "memory_mb": None, "pids_limit": None, "timeout_s": None, "notes": []}
    if mem:
        peak_mb = max(mem) / MiB
        out["memory_mb"] = max(cfg.SUGGEST_MIN_MEMORY_MB,
                               int(math.ceil(peak_mb * cfg.SUGGEST_MEM_FACTOR / cfg.SUGGEST_MEM_STEP_MB)) * cfg.SUGGEST_MEM_STEP_MB)
        out["notes"].append(f"RAM: đỉnh đo được {peak_mb:.0f} MB (gồm page cache/tmpfs nên có thể cao hơn RAM thật), "
                            f"hệ số {cfg.SUGGEST_MEM_FACTOR:g}, sàn {cfg.SUGGEST_MIN_MEMORY_MB} MB")
    else:
        out["notes"].append("RAM: không đọc được memory.peak (cgroup/nhân không hỗ trợ), giữ giá trị hiện tại")
    if pids:
        out["pids_limit"] = max(cfg.SUGGEST_MIN_PIDS,
                                int(math.ceil(max(pids) * cfg.SUGGEST_PIDS_FACTOR / cfg.SUGGEST_PIDS_STEP)) * cfg.SUGGEST_PIDS_STEP)
        out["notes"].append(f"pids: đỉnh đo được {max(pids)}, hệ số {cfg.SUGGEST_PIDS_FACTOR:g}, sàn {cfg.SUGGEST_MIN_PIDS}")
    else:
        out["notes"].append("pids: không đọc được pids.peak (cần nhân mới), giữ giá trị hiện tại")
    if walls:
        out["timeout_s"] = max(cfg.SUGGEST_MIN_TIMEOUT_S,
                               int(math.ceil(max(walls) * cfg.SUGGEST_TIMEOUT_FACTOR / cfg.SUGGEST_TIMEOUT_STEP_S)) * cfg.SUGGEST_TIMEOUT_STEP_S)
        out["notes"].append(f"timeout: thời gian tường dài nhất {max(walls):.1f} s, hệ số {cfg.SUGGEST_TIMEOUT_FACTOR:g}, "
                            f"sàn {cfg.SUGGEST_MIN_TIMEOUT_S} s")
    out["notes"].append("ĐỀ XUẤT dựa trên cảnh demo nhẹ; cảnh do LLM sinh có thể nặng hơn: đo lại với 30 đề dev trước khi chốt")
    return out


def collect_job_results(jobs_dir: Path, prefix: str = "render_") -> list[dict]:
    """Đọc result.json của các thư mục con `render_*` (không đi theo symlink; thư mục không tin được thì bỏ qua)."""
    out = []
    for entry in sorted(os.scandir(jobs_dir), key=lambda e: e.name):
        if entry.name.startswith(prefix) and entry.is_dir(follow_symlinks=False):
            try:
                r = sio.read_result(Path(entry.path))
            except (sio.SandboxIOError, OSError):
                continue
            if r is not None:
                out.append({**r, "_dir": entry.name})
    return out


def inspect_result(directory: Path) -> tuple[bool, list[str]]:
    """Kiểm kết quả của một lần render demo bằng đúng bộ đọc an toàn của điều phối."""
    lines: list[str] = []
    try:
        result = sio.read_result(directory)
    except (sio.SandboxIOError, OSError) as e:
        return False, [f"result.json không tin được: {e}"]
    if result is None:
        return False, ["không có result.json (container chết trước khi ghi?)"]
    lines.append(f"ok={result['ok']} error_class={result['error_class']} render_s={result['render_s']} "
                 f"video_s={result['video_s']} target={result['target_duration']} timing_overflow={result['timing_overflow']}")
    lines.append("đo tài nguyên: " + _fmt_peaks(result))
    if result["error_text"]:
        lines.append("error_text: " + result["error_text"].replace("\n", " | ")[:400])
    if not result["ok"]:
        return False, lines
    try:
        size = sio.copy_file_safe(directory, sio.VIDEO_REL, Path(tempfile.mkdtemp()) / "v.mp4", cfg.SANDBOX_MAX_VIDEO_BYTES)
        lines.append(f"video: {size} byte")
    except (sio.SandboxIOError, OSError) as e:
        return False, lines + [f"video không tin được: {e}"]
    return True, lines


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.sandbox_run")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("print-args", help="in JSON các đối số `docker run` (đến hết tên image)")
    p.add_argument("--workdir-host", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--image", default=cfg.SANDBOX_IMAGE)
    p.add_argument("--memory-mb", type=int, default=cfg.SANDBOX_MEMORY_MB)
    p.add_argument("--pids-limit", type=int, default=cfg.SANDBOX_PIDS_LIMIT)
    p.add_argument("--fsize-bytes", type=int, default=cfg.SANDBOX_FSIZE_BYTES)
    p.add_argument("--tex-openin", default=cfg.SANDBOX_TEX_OPENIN)
    p.add_argument("--no-read-only", action="store_true", help="CHỈ để chẩn đoán")
    d = sub.add_parser("prepare-demo", help="ghi job.json (và scene.py) mẫu vào một thư mục")
    d.add_argument("--dir", required=True)
    d.add_argument("--kind", choices=["code", "template", "smoke"], required=True)
    i = sub.add_parser("inspect-result", help="kiểm result.json và video bằng bộ đọc an toàn")
    i.add_argument("--dir", required=True)
    g = sub.add_parser("suggest-limits", help="ĐỀ XUẤT tài nguyên từ result.json của các thư mục render_* trong một thư mục")
    g.add_argument("--jobs-dir", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "print-args":
        spec = build_container_spec(a.workdir_host, a.name, image=a.image, memory_mb=a.memory_mb,
                                    pids_limit=a.pids_limit, fsize_bytes=a.fsize_bytes, tex_openin=a.tex_openin,
                                    read_only=not a.no_read_only)
        print(json.dumps({"args": to_cli_args(spec)}))
        return 0
    if a.cmd == "prepare-demo":
        job = prepare_demo(Path(a.dir), a.kind)
        print(f"đã ghi job {job['mode']} vào {a.dir}")
        return 0
    if a.cmd == "suggest-limits":
        results = collect_job_results(Path(a.jobs_dir))
        for r in results:
            print(f"{r['_dir']}: ok={r['ok']} " + _fmt_peaks(r))
        sug = suggest_limits(results)
        print(f"ĐỀ XUẤT (không phải kết luận) từ {sug['samples']} lần render đạt: memory_mb={sug['memory_mb']} "
              f"pids_limit={sug['pids_limit']} timeout_s={sug['timeout_s']}")
        print(f"hiện tại: memory_mb={cfg.SANDBOX_MEMORY_MB} pids_limit={cfg.SANDBOX_PIDS_LIMIT} timeout_s={cfg.SANDBOX_TIMEOUT_S:g}")
        for n in sug["notes"]:
            print("  - " + n)
        return 0
    ok, lines = inspect_result(Path(a.dir))
    for line in lines:
        print(line)
    print("KẾT QUẢ RENDER: " + ("ĐẠT" if ok else "KHÔNG ĐẠT"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
