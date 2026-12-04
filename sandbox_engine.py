"""Khởi chạy container sandbox qua Docker Engine API trên unix socket (phương án B của REPLY ESC-G2-3). CHƯA KIỂM CHỨNG
trong Docker thật (chưa có log). Chỉ dùng thư viện chuẩn: không thêm gói Python, không cần docker CLI trong image.

ĐIỀU KIỆN BẮT BUỘC (REPLY ESC-G2-3, quyết định 1):
  * docker.sock chỉ được gắn vào container ĐIỀU PHỐI (nơi giữ khóa). KHÔNG BAO GIỜ gắn vào container sandbox: container
    sandbox chỉ có đúng một mount là /work (xem spec_to_api_config và test chứng minh).
  * Tham số container chỉ đến từ mẫu cố định ContainerSpec (sandbox_run.build_container_spec): tên container, image, lệnh,
    đường dẫn thư mục tạm đều đã kiểm bằng regex; môi trường theo danh sách cho phép. Không có đường nào để người gọi
    thêm cờ tùy ý (Privileged, Binds, NetworkMode khác "none", ...).
  * docker.sock tương đương quyền root trên máy chủ Docker: chỉ dùng cho máy dev của một người (xem ESC-G2-3).

Thư mục tạm: điều phối chạy trong container nên thấy thư mục tạm ở /jobs/<tên>, còn Docker daemon cần đường dẫn trên
MÁY CHỦ (Windows: C:\\...\\jobs\\<tên>). run_job(root=/jobs, host_root=<đường dẫn máy chủ>) lo việc đổi đường dẫn.

CLI (chạy trong container điều phối, xem pipeline/scripts/run_engine_demo.ps1):
    python -m pipeline.sandbox_engine ping
    python -m pipeline.sandbox_engine demo --root /jobs --host-root C:\\...\\jobs [--kinds code,template,smoke]
    python -m pipeline.sandbox_engine probe --root /jobs --host-root C:\\...\\jobs     (chứng minh cách ly của container tạo qua API)
    python -m pipeline.sandbox_engine memhog --root /jobs --host-root C:\\...\\jobs    (chứng minh giới hạn RAM và cờ OOMKilled)
    python -m pipeline.sandbox_engine cleanup
"""
from __future__ import annotations

import argparse
import http.client
import json
import shutil
import socket
import struct
import sys
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Callable, Optional

from pipeline import config as cfg
from pipeline import sandbox_io as sio
from pipeline import sandbox_probe as sp
from pipeline import sandbox_run as sr
from pipeline.sandbox_run import ContainerOutcome, ContainerSpec, SandboxInfraError


# --------------------------------------------------------------------------
# Cấu hình tạo container: dẫn xuất từ ContainerSpec, tương đương từng cờ của to_cli_args
# --------------------------------------------------------------------------
def spec_to_api_config(spec: ContainerSpec) -> dict:
    """Thân JSON của POST /containers/create. Mỗi mục tương ứng một cờ trong sandbox_run.to_cli_args
    (test_sandbox_engine kiểm hai bên cùng nói một sự thật)."""
    sr.assert_env_allowed(spec.env)
    sr.validate_command(spec.command)
    mem = spec.memory_mb * 1024 * 1024
    conf: dict = {
        "Image": spec.image,
        "User": spec.user,
        "Env": [f"{k}={v}" for k, v in sorted(spec.env.items())],
        "WorkingDir": cfg.SANDBOX_WORKDIR,
        "Labels": dict(spec.labels),
        "NetworkDisabled": True,
        "AttachStdin": False, "AttachStdout": False, "AttachStderr": False, "OpenStdin": False, "Tty": False,
        "HostConfig": {
            "NetworkMode": "none",
            "Privileged": False,
            "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges:true"],
            "ReadonlyRootfs": bool(spec.read_only),
            "Init": True,
            "AutoRemove": False,                       # tự xóa sau khi lấy log, mã thoát và cờ OOMKilled
            "Memory": mem,
            "MemorySwap": mem,
            "PidsLimit": spec.pids_limit,
            "NanoCpus": int(spec.cpus * 1_000_000_000),
            "IpcMode": "private",
            "Ulimits": [{"Name": "fsize", "Soft": spec.fsize_bytes, "Hard": spec.fsize_bytes},
                        {"Name": "core", "Soft": 0, "Hard": 0}],
            "Tmpfs": {"/tmp": f"rw,nosuid,nodev,size={spec.tmpfs_mb}m"},
            # MỘT mount duy nhất (thư mục tạm). Không có Binds, không có docker.sock.
            "Mounts": [{"Type": "bind", "Source": spec.host_workdir, "Target": cfg.SANDBOX_WORKDIR, "ReadOnly": False}],
            # chặn log của container phình trên đĩa máy chủ nếu mã LLM in hàng gigabyte
            "LogConfig": {"Type": "json-file", "Config": {"max-size": cfg.SANDBOX_LOG_MAX_SIZE, "max-file": "1"}},
        },
    }
    if spec.command:
        conf["Cmd"] = list(spec.command)
    return conf


# --------------------------------------------------------------------------
# Máy khách HTTP trên unix socket
# --------------------------------------------------------------------------
class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: str, timeout: float) -> None:
        super().__init__("localhost", timeout=timeout)
        self.socket_path = socket_path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        try:
            sock.connect(self.socket_path)
        except BaseException:
            sock.close()
            raise
        self.sock = sock


def demux_logs(data: bytes) -> tuple[bytes, bytes]:
    """Tách luồng log đa kênh của Docker (container không TTY): khung = 1 byte loại (1 stdout, 2 stderr), 3 byte 0,
    4 byte độ dài big-endian, rồi dữ liệu. Khung cụt hoặc loại lạ thì bỏ qua phần hỏng, không ném lỗi."""
    out, err, i, n = bytearray(), bytearray(), 0, len(data)
    while i + 8 <= n:
        kind = data[i]
        size = struct.unpack(">I", data[i + 4:i + 8])[0]
        payload = data[i + 8:i + 8 + size]
        if kind == 1:
            out += payload
        elif kind == 2:
            err += payload
        i += 8 + size
    return bytes(out), bytes(err)


def _tail(b: bytes, n: int) -> str:
    return (b[-n:] if len(b) > n else b).decode("utf-8", "replace")


class DockerAPI:
    """Phần tối thiểu của Docker Engine API mà sandbox cần. Mọi lỗi kết nối hoặc phản hồi bất thường là SandboxInfraError
    (lỗi hạ tầng, KHÔNG phải lỗi của mã LLM)."""

    def __init__(self, socket_path: str = cfg.DOCKER_SOCKET, *, timeout: float = cfg.SANDBOX_API_TIMEOUT_S) -> None:
        self.socket_path, self.timeout = socket_path, timeout

    def _request(self, method: str, path: str, *, body: Optional[dict] = None, timeout: Optional[float] = None,
                 ok: tuple = (200, 201, 204), tolerate: tuple = (), read_limit: int = 1 << 20) -> tuple[int, bytes]:
        conn = UnixHTTPConnection(self.socket_path, timeout if timeout is not None else self.timeout)
        payload = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Host": "docker", "Content-Type": "application/json"} if payload is not None else {"Host": "docker"}
        try:
            conn.request(method, path, body=payload, headers=headers)
            resp = conn.getresponse()
            data = resp.read(read_limit)
            status = resp.status
        except (FileNotFoundError, ConnectionRefusedError, PermissionError) as e:
            raise SandboxInfraError(f"không kết nối được Docker socket {self.socket_path!r} ({type(e).__name__}); "
                                    "container điều phối đã gắn socket chưa?") from None
        except (OSError, http.client.HTTPException) as e:
            if isinstance(e, (socket.timeout, TimeoutError)):
                raise
            raise SandboxInfraError(f"lỗi giao tiếp với Docker API {method} {path.split('?')[0]}: {type(e).__name__}") from None
        finally:
            conn.close()
        if status in ok or status in tolerate:
            return status, data
        msg = ""
        try:
            msg = json.loads(data.decode("utf-8", "replace")).get("message", "")
        except (ValueError, AttributeError):
            msg = data[:200].decode("utf-8", "replace")
        what = f"Docker API {method} {path.split('?')[0]} trả {status}: {msg[:200]}"
        if status == 404 and "No such image" in msg:
            what += " (image chưa có trên máy chủ Docker: build trước; sandbox không tự kéo image)"
        raise SandboxInfraError(what)

    def ping(self) -> bool:
        status, data = self._request("GET", "/_ping")
        return data.strip() == b"OK"

    def create(self, name: str, config: dict) -> str:
        _, data = self._request("POST", "/containers/create?" + urllib.parse.urlencode({"name": name}), body=config)
        cid = json.loads(data.decode("utf-8")).get("Id")
        if not isinstance(cid, str) or not cid:
            raise SandboxInfraError("Docker API không trả Id container")
        return cid

    def start(self, cid: str) -> None:
        self._request("POST", f"/containers/{cid}/start", tolerate=(304,))

    def wait(self, cid: str, timeout: float) -> int:
        """Chờ container dừng. Ném socket.timeout/TimeoutError nếu quá hạn (người gọi giết container)."""
        _, data = self._request("POST", f"/containers/{cid}/wait?condition=not-running", timeout=timeout)
        code = json.loads(data.decode("utf-8")).get("StatusCode")
        if isinstance(code, bool) or not isinstance(code, int):
            raise SandboxInfraError("Docker API không trả StatusCode")
        return code

    def inspect(self, cid: str) -> dict:
        _, data = self._request("GET", f"/containers/{cid}/json")
        obj = json.loads(data.decode("utf-8"))
        return obj if isinstance(obj, dict) else {}

    def logs(self, cid: str) -> tuple[str, str]:
        _, data = self._request("GET", f"/containers/{cid}/logs?stdout=1&stderr=1&timestamps=0",
                                read_limit=cfg.SANDBOX_LOG_READ_LIMIT)
        out, err = demux_logs(data)
        return _tail(out, cfg.SANDBOX_OUTPUT_TAIL_BYTES), _tail(err, cfg.SANDBOX_OUTPUT_TAIL_BYTES)

    def kill(self, cid: str) -> None:
        self._request("POST", f"/containers/{cid}/kill", tolerate=(404, 409))      # 409: đã dừng

    def remove(self, cid: str) -> None:
        self._request("DELETE", f"/containers/{cid}?force=1&v=1", tolerate=(404,))

    def list_labelled(self, label: str) -> list[str]:
        flt = urllib.parse.quote(json.dumps({"label": [label]}))
        _, data = self._request("GET", f"/containers/json?all=1&filters={flt}")
        return [c["Id"] for c in json.loads(data.decode("utf-8")) if isinstance(c, dict) and isinstance(c.get("Id"), str)]


# --------------------------------------------------------------------------
# Chạy một container và trả ContainerOutcome (cùng kiểu với đường docker CLI)
# --------------------------------------------------------------------------
def run_container(api: DockerAPI, spec: ContainerSpec, timeout_s: float) -> ContainerOutcome:
    cid = api.create(spec.name, spec_to_api_config(spec))
    try:
        t0 = time.monotonic()
        api.start(cid)
        timed_out = False
        try:
            rc: Optional[int] = api.wait(cid, timeout_s)
        except (socket.timeout, TimeoutError):
            timed_out = True
            api.kill(cid)                                            # giết CONTAINER, rồi chờ nó dừng hẳn
            try:
                rc = api.wait(cid, 30.0)
            except (socket.timeout, TimeoutError, SandboxInfraError):
                rc = None
        wall = time.monotonic() - t0
        try:
            oom = bool(api.inspect(cid).get("State", {}).get("OOMKilled"))
        except SandboxInfraError:
            oom = False
        try:
            out, err = api.logs(cid)
        except SandboxInfraError:
            out, err = "", ""
        return ContainerOutcome(rc, timed_out, out, err, wall, oom)
    finally:
        try:
            api.remove(cid)                                          # luôn dọn, kể cả khi lỗi giữa chừng
        except SandboxInfraError:
            pass


def make_backend(socket_path: str = cfg.DOCKER_SOCKET) -> Callable[[ContainerSpec, float], ContainerOutcome]:
    """Backend cho sandbox_run.run_job(backend=...)."""
    api = DockerAPI(socket_path)

    def backend(spec: ContainerSpec, timeout_s: float) -> ContainerOutcome:
        return run_container(api, spec, timeout_s)
    return backend


def cleanup_orphans(api: DockerAPI) -> int:
    """Xóa mọi container còn sót có nhãn sandbox. Trả số container đã xóa."""
    ids = api.list_labelled(f"{cfg.SANDBOX_LABEL}=1")
    for cid in ids:
        api.remove(cid)
    return len(ids)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def _demo(root: str, host_root: str, kinds: list[str], socket_path: str, image: str, tex_openin: str) -> int:
    backend = make_backend(socket_path)
    rows, all_ok = [], True
    for kind in kinds:
        job, source = sr.demo_job_and_source(kind)
        dest = Path(root) / f"engine_{kind}.mp4"
        try:
            res = sr.run_job(job, source, root=Path(root), host_root=host_root, dest_video=dest, image=image,
                             backend=backend, tex_openin=tex_openin)
        except SandboxInfraError as e:
            print(f"[{kind}] LỖI HẠ TẦNG: {e}")
            all_ok = False
            continue
        r = res.result or {}
        size = dest.stat().st_size if res.video_path and dest.exists() else 0
        print(f"[{kind}] ok={res.ok} error_class={res.error_class} rc={res.returncode} timed_out={res.timed_out} "
              f"wall_s={res.wall_s} video={size} byte {sr._fmt_peaks(r) if r else ''}")
        if not res.ok:
            all_ok = False
            print("    bằng chứng: " + res.evidence.replace("\n", " | ")[:600])
            if res.note:
                print("    ghi chú: " + res.note)
        rows.append(r)
    sug = sr.suggest_limits([r for r in rows if r])
    print(f"ĐỀ XUẤT (không phải kết luận): memory_mb={sug['memory_mb']} pids_limit={sug['pids_limit']} timeout_s={sug['timeout_s']}")
    print("KẾT QUẢ ENGINE API: " + ("ĐẠT" if all_ok else "KHÔNG ĐẠT"))
    return 0 if all_ok else 1


PROBE_MEMORY_MB, PROBE_PIDS, PROBE_FSIZE = 256, 48, 4 * 1024 * 1024


def _tmp_workdir(root: str) -> Path:
    return sr.create_workdir(Path(root))


def _probe(root: str, host_root: str, socket_path: str, image: str) -> int:
    """Chạy probe cách ly trong container TẠO QUA ENGINE API rồi đối chiếu báo cáo (cùng hàm verify với phương án CLI).
    Chạy trong container điều phối có ANTHROPIC_API_KEY giả: container sandbox không được thấy khóa đó."""
    api = DockerAPI(socket_path)
    wd = _tmp_workdir(root)
    decoy_dir = wd.parent / "decoy"
    decoy = f"DECOY_{uuid.uuid4().hex[:12]}.txt"
    marker = "dau-hieu-" + uuid.uuid4().hex[:12]
    try:
        decoy_dir.mkdir(exist_ok=True)
        (decoy_dir / decoy).write_text("tệp mồi: container sandbox không được thấy", encoding="utf-8")
        (wd / "marker.txt").write_text(marker, encoding="utf-8")
        spec = sr.build_container_spec(
            sr.join_host_path(host_root, wd.name), f"toan-sbx-{uuid.uuid4().hex[:12]}", image=image,
            memory_mb=PROBE_MEMORY_MB, pids_limit=PROBE_PIDS, fsize_bytes=PROBE_FSIZE,
            command=("python", "-m", "pipeline.sandbox_probe", "probe", "--workdir", cfg.SANDBOX_WORKDIR,
                     "--report", f"{cfg.SANDBOX_WORKDIR}/report.json", "--marker-file", "marker.txt",
                     "--decoy-name", decoy, "--pids-spawn-max", "200", "--fsize-test-mib", "8"))
        outcome = run_container(api, spec, 120.0)
        print(f"probe: mã thoát {outcome.returncode}, {outcome.wall_s:.1f}s")
        if outcome.returncode != 0:
            print("stderr: " + outcome.stderr_tail[-600:].replace("\n", " | "))
        try:
            report = json.loads(sio.read_text_safe(wd, "report.json", 1 << 20))
        except (sio.SandboxIOError, OSError, ValueError) as e:
            print(f"KHÔNG ĐẠT: không đọc được report.json ({type(e).__name__}: {e})")
            print("CÁCH LY (ENGINE API): KHÔNG ĐẠT")
            return 1
        failures = sp.verify_report(report, expect_pids=PROBE_PIDS, expect_fsize=PROBE_FSIZE, expect_marker=marker)
        for f in failures:
            print("KHÔNG ĐẠT:", f)
        print("CÁCH LY (ENGINE API): " + ("ĐẠT" if not failures else f"KHÔNG ĐẠT ({len(failures)} mục)"))
        return 0 if not failures else 1
    finally:
        shutil.rmtree(wd, ignore_errors=True)
        shutil.rmtree(decoy_dir, ignore_errors=True)


def _memhog(root: str, host_root: str, socket_path: str, image: str) -> int:
    """Container bị giới hạn RAM phải bị giết: mã thoát 137 và Docker báo OOMKilled."""
    api = DockerAPI(socket_path)
    wd = _tmp_workdir(root)
    try:
        spec = sr.build_container_spec(
            sr.join_host_path(host_root, wd.name), f"toan-sbx-{uuid.uuid4().hex[:12]}", image=image,
            memory_mb=PROBE_MEMORY_MB, pids_limit=PROBE_PIDS, fsize_bytes=PROBE_FSIZE,
            command=("python", "-m", "pipeline.sandbox_probe", "memhog", "--cap-mib", "1500"))
        outcome = run_container(api, spec, 120.0)
        ok = outcome.returncode == 137 and outcome.oom_killed
        print(f"memhog: mã thoát {outcome.returncode}, OOMKilled={outcome.oom_killed}, {outcome.wall_s:.1f}s "
              "(mã 3 nghĩa là KHÔNG bị giới hạn)")
        print("GIỚI HẠN RAM (ENGINE API): " + ("ĐẠT" if ok else "KHÔNG ĐẠT"))
        return 0 if ok else 1
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.sandbox_engine")
    ap.add_argument("--socket", default=cfg.DOCKER_SOCKET)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ping", help="kiểm tra kết nối Docker socket")
    sub.add_parser("cleanup", help="xóa container sandbox còn sót (theo nhãn)")
    for name, help_ in (("probe", "chứng minh cách ly của container tạo qua API"),
                        ("memhog", "chứng minh giới hạn RAM và cờ OOMKilled")):
        q = sub.add_parser(name, help=help_)
        q.add_argument("--root", required=True)
        q.add_argument("--host-root", required=True)
        q.add_argument("--image", default=cfg.SANDBOX_IMAGE)
    d = sub.add_parser("demo", help="chạy các cảnh demo trong container sandbox qua Engine API")
    d.add_argument("--root", required=True, help="thư mục tạm nhìn từ container điều phối, ví dụ /jobs")
    d.add_argument("--host-root", required=True, help="cùng thư mục đó nhìn từ MÁY CHỦ Docker, ví dụ C:\\\\...\\\\jobs")
    d.add_argument("--kinds", default="code,template,smoke")
    d.add_argument("--image", default=cfg.SANDBOX_IMAGE)
    d.add_argument("--tex-openin", default=cfg.SANDBOX_TEX_OPENIN)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "ping":
            ok = DockerAPI(a.socket).ping()
            print(f"Docker API qua {a.socket}: " + ("OK" if ok else "phản hồi lạ"))
            return 0 if ok else 1
        if a.cmd == "cleanup":
            print(f"đã xóa {cleanup_orphans(DockerAPI(a.socket))} container sandbox còn sót")
            return 0
        if a.cmd == "probe":
            return _probe(a.root, a.host_root, a.socket, a.image)
        if a.cmd == "memhog":
            return _memhog(a.root, a.host_root, a.socket, a.image)
        kinds = [k for k in a.kinds.split(",") if k]
        return _demo(a.root, a.host_root, kinds, a.socket, a.image, a.tex_openin)
    except SandboxInfraError as e:
        print(f"LỖI HẠ TẦNG: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
