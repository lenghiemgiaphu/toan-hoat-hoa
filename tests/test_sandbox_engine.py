"""Khởi chạy container sandbox qua Docker Engine API (phương án B, REPLY ESC-G2-3). Thuần Python, chỉ thư viện chuẩn.
Docker thật được thay bằng một máy chủ HTTP giả trên unix socket THẬT: kiểm máy khách, luồng gọi, dọn dẹp và cấu hình bảo mật.
Những test này KHÔNG chứng minh Docker thật chấp nhận cấu hình; việc đó cần chạy tay pipeline/scripts/run_engine_demo.ps1."""
import contextlib
import io
import json
import os
import shutil
import socket
import socketserver
import struct
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler

import pytest

from pipeline import config as cfg
from pipeline import errors
from pipeline import sandbox_engine as se
from pipeline import sandbox_io as sio
from pipeline import sandbox_run as sr

pytestmark = pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="cần unix socket")

JOB = {"version": 1, "mode": "code", "quality": "480p", "duration": 8.0, "class_name": "Scene_1"}
OK_RESULT = {"ok": True, "error_class": None, "error_text": None, "render_s": 2.0, "video_s": 8.0,
             "target_duration": 8.0, "timing_overflow": False, "drift": [], "bounds_violations": [], "violations": [],
             "wall_s": 3.0, "peak_memory_bytes": 700 * 1024 * 1024, "peak_pids": 30}
MiB = 1024 * 1024


def frame(kind, payload):
    return bytes([kind, 0, 0, 0]) + struct.pack(">I", len(payload)) + payload


class State:
    def __init__(self, **kw):
        self.calls, self.created, self.configs, self.removed, self.killed_ids = [], {}, {}, [], []
        self.exit_code, self.oom, self.hang = 0, False, False
        self.logs = frame(1, b"xin chao\n") + frame(2, b"loi nho\n")
        self.fail = {}                      # chuỗi con của "METHOD path" -> (status, message)
        self.on_start = None                # hàm(config) mô phỏng việc container ghi vào thư mục tạm
        self.killed = threading.Event()
        self.__dict__.update(kw)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def _send(self, status, body=b"", ctype="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _route(self, method):
        st = self.server.state
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else None
        key = f"{method} {self.path}"
        st.calls.append(key)
        for frag, (status, msg) in st.fail.items():
            if frag in key:
                return self._send(status, json.dumps({"message": msg}).encode())
        path = urllib.parse.urlparse(self.path)
        parts = path.path.strip("/").split("/")
        if path.path == "/_ping":
            return self._send(200, b"OK", "text/plain")
        if method == "POST" and path.path == "/containers/create":
            name = urllib.parse.parse_qs(path.query)["name"][0]
            cid = "c" + "0" * 11 + str(len(st.created) + 1)
            st.created[cid], st.configs[cid] = name, body
            return self._send(201, json.dumps({"Id": cid, "Warnings": []}).encode())
        if method == "GET" and path.path == "/containers/json":
            return self._send(200, json.dumps([{"Id": c} for c in st.created if c not in st.removed]).encode())
        if len(parts) >= 3 and parts[0] == "containers":
            cid, action = parts[1], parts[2] if len(parts) > 2 else ""
            if cid not in st.created:
                return self._send(404, json.dumps({"message": "No such container"}).encode())
            if action == "start":
                if st.on_start:
                    st.on_start(st.configs[cid])
                return self._send(204)
            if action == "wait":
                if st.hang:                                  # container "treo" cho tới khi bị kill, rồi thoát 137
                    st.killed.wait(10)
                    code = 137
                else:
                    code = st.exit_code
                return self._send(200, json.dumps({"StatusCode": code}).encode())
            if action == "json":
                return self._send(200, json.dumps({"State": {"OOMKilled": st.oom, "ExitCode": st.exit_code}}).encode())
            if action == "logs":
                return self._send(200, st.logs, "application/vnd.docker.raw-stream")
            if action == "kill":
                st.killed_ids.append(cid)
                st.killed.set()
                return self._send(204)
        if method == "DELETE" and len(parts) == 2 and parts[0] == "containers":
            st.removed.append(parts[1])
            return self._send(204)
        return self._send(400, json.dumps({"message": f"không hỗ trợ {key}"}).encode())

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_DELETE(self):
        self._route("DELETE")


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def handle_error(self, request, client_address):          # khách đóng kết nối khi quá hạn: không in rác ra log
        pass


@contextlib.contextmanager
def fake_docker(**kw):
    d = tempfile.mkdtemp(prefix="dk", dir="/tmp")          # đường dẫn socket phải ngắn (< 108 ký tự)
    path = os.path.join(d, "d.sock")
    srv = Server(path, Handler)
    srv.state = State(**kw)
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    try:
        yield path, srv.state
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(d, ignore_errors=True)


def spec(**kw):
    return sr.build_container_spec("/host/jobs/job_1", "toan-sbx-test1", command=("python", "-m", "pipeline.sandbox_child", "/work"), **kw)


def writes_into_mount(result=None, video=b"FAKE-MP4"):
    def on_start(config):
        wd = config["HostConfig"]["Mounts"][0]["Source"]
        os.makedirs(os.path.join(wd, "output"), exist_ok=True)
        with open(os.path.join(wd, "output", "scene.mp4"), "wb") as f:
            f.write(video)
        sio.write_result(wd, result or OK_RESULT)
    return on_start


# ---------------------------------------------------------------- cấu hình tạo container
def test_api_config_security_fields():
    c = se.spec_to_api_config(spec(memory_mb=300, pids_limit=77, fsize_bytes=4096))
    h = c["HostConfig"]
    assert h["NetworkMode"] == "none" and c["NetworkDisabled"] is True
    assert h["Privileged"] is False and h["CapDrop"] == ["ALL"] and h["SecurityOpt"] == ["no-new-privileges:true"]
    assert h["ReadonlyRootfs"] is True and h["Init"] is True and h["IpcMode"] == "private"
    assert h["Memory"] == h["MemorySwap"] == 300 * MiB and h["PidsLimit"] == 77
    assert {"Name": "fsize", "Soft": 4096, "Hard": 4096} in h["Ulimits"] and {"Name": "core", "Soft": 0, "Hard": 0} in h["Ulimits"]
    assert h["Tmpfs"]["/tmp"].startswith("rw,nosuid,nodev,size=")
    assert h["LogConfig"]["Config"]["max-size"] == cfg.SANDBOX_LOG_MAX_SIZE
    assert c["User"] == "10001:10001" and c["WorkingDir"] == "/work" and c["Cmd"] == ["python", "-m", "pipeline.sandbox_child", "/work"]


def test_api_config_has_exactly_one_mount_and_never_the_docker_socket():
    c = se.spec_to_api_config(spec())
    assert c["HostConfig"]["Mounts"] == [{"Type": "bind", "Source": "/host/jobs/job_1", "Target": "/work", "ReadOnly": False}]
    blob = json.dumps(c)
    assert "docker.sock" not in blob and "Binds" not in blob and "VolumesFrom" not in blob and "Devices" not in blob


def test_api_config_keys_are_a_fixed_template():
    """Không có đường nào để thêm khóa tùy ý (Privileged=true, PidMode=host, Binds...): tập khóa là cố định."""
    c = se.spec_to_api_config(spec())
    assert set(c) == {"Image", "User", "Env", "WorkingDir", "Labels", "NetworkDisabled", "AttachStdin", "AttachStdout",
                      "AttachStderr", "OpenStdin", "Tty", "HostConfig", "Cmd"}
    assert set(c["HostConfig"]) == {"NetworkMode", "Privileged", "CapDrop", "SecurityOpt", "ReadonlyRootfs", "Init",
                                    "AutoRemove", "Memory", "MemorySwap", "PidsLimit", "NanoCpus", "IpcMode", "Ulimits",
                                    "Tmpfs", "Mounts", "LogConfig"}
    assert "Cmd" not in se.spec_to_api_config(sr.build_container_spec("/h/w", "n-1"))        # không có lệnh thì bỏ Cmd


def test_api_config_env_is_allowlisted_and_has_no_secrets():
    c = se.spec_to_api_config(spec())
    names = {e.split("=", 1)[0] for e in c["Env"]}
    assert names <= sr.ALLOWED_ENV_NAMES and "ANTHROPIC_API_KEY" not in " ".join(c["Env"])
    assert "openin_any=a" in c["Env"] and "openout_any=p" in c["Env"]
    tampered = sr.ContainerSpec(image="i", name="n", host_workdir="/w", env={"ANTHROPIC_API_KEY": "x"})
    with pytest.raises(sr.SandboxConfigError):
        se.spec_to_api_config(tampered)
    bad_cmd = sr.ContainerSpec(image="i", name="n", host_workdir="/w", env=sr.default_env(), command=("sh", "-c", "id"))
    with pytest.raises(sr.SandboxConfigError):
        se.spec_to_api_config(bad_cmd)


def test_cli_args_and_api_config_say_the_same_thing():
    s = spec(memory_mb=300, pids_limit=77, fsize_bytes=4096, tmpfs_mb=64, cpus=1.5)
    a, c = sr.to_cli_args(s), se.spec_to_api_config(spec(memory_mb=300, pids_limit=77, fsize_bytes=4096, tmpfs_mb=64, cpus=1.5))
    h = c["HostConfig"]

    def after(flag):
        return [a[i + 1] for i, x in enumerate(a) if x == flag]

    assert after("--network") == [h["NetworkMode"]]
    assert after("--user") == [c["User"]] and after("--workdir") == [c["WorkingDir"]]
    assert after("--cap-drop") == h["CapDrop"] and after("--security-opt") == h["SecurityOpt"]
    assert ("--read-only" in a) == h["ReadonlyRootfs"] and "--init" in a and h["Init"]
    assert after("--memory") == [f"{h['Memory'] // MiB}m"] == after("--memory-swap")
    assert after("--pids-limit") == [str(h["PidsLimit"])] and after("--cpus") == [f"{h['NanoCpus'] / 1e9:g}"]
    assert sorted(after("--ulimit")) == sorted(f"{u['Name']}={u['Soft']}:{u['Hard']}" for u in h["Ulimits"])
    assert after("--tmpfs") == [f"/tmp:{h['Tmpfs']['/tmp']}"]
    m = h["Mounts"][0]
    assert after("--mount") == [f"type=bind,source={m['Source']},target={m['Target']}"]
    assert sorted(after("-e")) == sorted(c["Env"])
    assert sorted(after("--label")) == sorted(f"{k}={v}" for k, v in c["Labels"].items())
    assert a[a.index(c["Image"]):] == [c["Image"], *c["Cmd"]]


# ---------------------------------------------------------------- máy khách và luồng chạy
def test_ping_and_unreachable_socket(tmp_path):
    with fake_docker() as (sock, st):
        assert se.DockerAPI(sock).ping() is True
    with pytest.raises(sr.SandboxInfraError, match="không kết nối được Docker socket"):
        se.DockerAPI(str(tmp_path / "khong_co.sock")).ping()


def test_run_container_full_flow_order_and_cleanup():
    with fake_docker(exit_code=3) as (sock, st):
        out = se.run_container(se.DockerAPI(sock), spec(), 5.0)
        assert (out.returncode, out.timed_out, out.oom_killed) == (3, False, False)
        assert out.stdout_tail == "xin chao\n" and out.stderr_tail == "loi nho\n" and out.wall_s >= 0
        names = [c.split(" ")[0] + " " + c.split(" ")[1].split("?")[0].rsplit("/", 1)[-1] for c in st.calls]
        assert names == ["POST create", "POST start", "POST wait", "GET json", "GET logs", "DELETE c000000000001"]
        assert st.removed == ["c000000000001"]
        body = st.configs["c000000000001"]
        assert st.created["c000000000001"] == "toan-sbx-test1" and body["HostConfig"]["NetworkMode"] == "none"


def test_oom_killed_flag_is_reported():
    with fake_docker(exit_code=137, oom=True) as (sock, st):
        out = se.run_container(se.DockerAPI(sock), spec(), 5.0)
        assert out.returncode == 137 and out.oom_killed is True


def test_timeout_kills_the_container_and_removes_it():
    with fake_docker(hang=True) as (sock, st):
        out = se.run_container(se.DockerAPI(sock), spec(), 0.3)
        assert out.timed_out is True and out.returncode == 137
        assert st.killed_ids == ["c000000000001"] and st.removed == ["c000000000001"]


def test_missing_image_is_infra_error_with_hint_and_nothing_to_remove():
    with fake_docker(fail={"POST /containers/create": (404, "No such image: toan-pipeline:latest")}) as (sock, st):
        with pytest.raises(sr.SandboxInfraError, match="image chưa có") as ei:
            se.run_container(se.DockerAPI(sock), spec(), 5.0)
        assert "404" in str(ei.value) and st.removed == []


def test_start_failure_still_removes_the_created_container():
    with fake_docker(fail={"/start": (500, "invalid mount config: bind source path does not exist")}) as (sock, st):
        with pytest.raises(sr.SandboxInfraError, match="bind source"):
            se.run_container(se.DockerAPI(sock), spec(), 5.0)
        assert st.removed == ["c000000000001"]


def test_kill_of_already_stopped_container_is_tolerated():
    with fake_docker(fail={"/kill": (409, "Container is not running")}) as (sock, st):
        cid = se.DockerAPI(sock).create("n-1", se.spec_to_api_config(spec()))
        se.DockerAPI(sock).kill(cid)                      # không ném lỗi


def test_logs_are_bounded():
    huge = frame(2, b"x" * (3 * 1024 * 1024)) + frame(2, b"DONG-CUOI\n")
    with fake_docker(logs=huge) as (sock, st):
        out = se.run_container(se.DockerAPI(sock), spec(), 5.0)
    assert len(out.stderr_tail) <= cfg.SANDBOX_OUTPUT_TAIL_BYTES and out.stdout_tail == ""


def test_demux_logs():
    data = frame(1, b"a") + frame(2, b"b") + frame(1, b"c") + frame(0, b"stdin-bi-bo-qua") + frame(7, b"loai-la")
    assert se.demux_logs(data) == (b"ac", b"b")
    assert se.demux_logs(frame(1, b"hello")[:-2]) == (b"hel", b"")        # khung cụt: lấy phần có, không ném lỗi
    assert se.demux_logs(b"") == (b"", b"") and se.demux_logs(b"\x01\x00\x00") == (b"", b"")


def test_cleanup_orphans_removes_each_labelled_container():
    with fake_docker() as (sock, st):
        api = se.DockerAPI(sock)
        a, b = api.create("n-1", se.spec_to_api_config(spec())), api.create("n-2", se.spec_to_api_config(spec()))
        assert se.cleanup_orphans(api) == 2
        assert sorted(st.removed) == sorted([a, b])
        assert any("filters=" in c and "toan-sandbox" in urllib.parse.unquote(c) for c in st.calls)


def test_unexpected_http_error_is_infra_error():
    with fake_docker(fail={"/_ping": (500, "daemon đang sập")}) as (sock, st):
        with pytest.raises(sr.SandboxInfraError, match="500"):
            se.DockerAPI(sock).ping()


# ---------------------------------------------------------------- run_job qua backend Engine API
def test_run_job_through_engine_backend(tmp_path):
    with fake_docker(on_start=writes_into_mount()) as (sock, st):
        root = tmp_path / "jobs"
        res = sr.run_job(JOB, "from manim import *\n", root=root, host_root=str(root), dest_video=tmp_path / "v.mp4",
                         backend=se.make_backend(sock))
    assert res.ok and res.error_class is None and (tmp_path / "v.mp4").read_bytes() == b"FAKE-MP4"
    assert res.result["peak_memory_bytes"] == 700 * MiB and res.result["peak_pids"] == 30
    assert os.listdir(root) == [] and len(st.removed) == 1


def test_run_job_engine_oom_maps_to_oom_class(tmp_path):
    with fake_docker(exit_code=137, oom=True) as (sock, st):
        res = sr.run_job(JOB, "x = 1\n", root=tmp_path / "jobs", backend=se.make_backend(sock))
    assert not res.ok and res.error_class == errors.OOM


def test_run_job_engine_timeout(tmp_path):
    with fake_docker(hang=True) as (sock, st):
        res = sr.run_job(JOB, "x = 1\n", root=tmp_path / "jobs", backend=se.make_backend(sock), timeout_s=0.3)
    assert res.timed_out and res.error_class == errors.TIMEOUT and len(st.killed_ids) == 1


def test_run_job_engine_host_root_mapping_reaches_the_mount_source(tmp_path):
    with fake_docker() as (sock, st):
        sr.run_job(JOB, "x = 1\n", root=tmp_path / "jobs", host_root="C:\\Users\\x\\jobs", backend=se.make_backend(sock))
    src = st.configs["c000000000001"]["HostConfig"]["Mounts"][0]["Source"]
    assert src.startswith("C:\\Users\\x\\jobs\\job_") and "/" not in src


# ---------------------------------------------------------------- CLI
def test_cli_ping_and_cleanup_and_errors(tmp_path):
    with fake_docker() as (sock, st):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert se.main(["--socket", sock, "ping"]) == 0
            assert se.main(["--socket", sock, "cleanup"]) == 0
        assert "OK" in buf.getvalue() and "đã xóa 0" in buf.getvalue()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        assert se.main(["--socket", str(tmp_path / "khong_co.sock"), "ping"]) == 2
    assert "LỖI HẠ TẦNG" in buf.getvalue()


def test_cli_demo_end_to_end_with_fake_docker(tmp_path):
    with fake_docker(on_start=writes_into_mount()) as (sock, st):
        buf = io.StringIO()
        root = tmp_path / "jobs"
        root.mkdir()
        with contextlib.redirect_stdout(buf):
            rc = se.main(["--socket", sock, "demo", "--root", str(root), "--host-root", str(root), "--kinds", "code,smoke"])
    out = buf.getvalue()
    assert rc == 0 and "KẾT QUẢ ENGINE API: ĐẠT" in out and "[code] ok=True" in out and "[smoke] ok=True" in out
    assert "peak_ram=700 MB" in out and "ĐỀ XUẤT" in out
    assert (root / "engine_code.mp4").exists()


def test_cli_demo_reports_failure_and_exit_code(tmp_path):
    with fake_docker(exit_code=1) as (sock, st):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = se.main(["--socket", sock, "demo", "--root", str(tmp_path), "--host-root", str(tmp_path), "--kinds", "smoke"])
    assert rc == 1 and "KẾT QUẢ ENGINE API: KHÔNG ĐẠT" in buf.getvalue()


def test_engine_module_is_stdlib_only_and_has_no_exec():
    import ast
    from pathlib import Path

    tree = ast.parse(Path(se.__file__).read_text(encoding="utf-8"))
    roots = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            roots |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            roots.add((n.module or "").split(".")[0])
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            assert n.func.id not in ("exec", "eval", "compile", "__import__"), n.func.id
    assert not (roots & {"requests", "docker", "urllib3", "numpy", "manim", "anthropic", "subprocess", "os"}), roots


# ---------------------------------------------------------------- probe và memhog qua Engine API
def writes_probe_report(mutate=None):
    """Mô phỏng probe trong container: đọc marker.txt trong thư mục mount và ghi report.json hợp lệ."""
    from pipeline.tests.test_sandbox_probe import good

    def on_start(config):
        wd = config["HostConfig"]["Mounts"][0]["Source"]
        with open(os.path.join(wd, "marker.txt"), encoding="utf-8") as f:
            marker = f.read()
        r = good()
        r["fs"]["marker_text"] = marker
        if mutate:
            mutate(r)
        with open(os.path.join(wd, "report.json"), "w", encoding="utf-8") as f:
            json.dump(r, f)
    return on_start


def run_cli(sock, *args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = se.main(["--socket", sock, *args])
    return rc, buf.getvalue()


def test_cli_probe_uses_small_limits_and_fixed_command_and_passes(tmp_path):
    root = tmp_path / "jobs"
    root.mkdir()
    with fake_docker(on_start=writes_probe_report()) as (sock, st):
        rc, out = run_cli(sock, "probe", "--root", str(root), "--host-root", str(root))
        cfgbody = st.configs["c000000000001"]
    assert rc == 0 and "CÁCH LY (ENGINE API): ĐẠT" in out
    h = cfgbody["HostConfig"]
    assert h["Memory"] == 256 * MiB and h["PidsLimit"] == 48 and {"Name": "fsize", "Soft": 4 * MiB, "Hard": 4 * MiB} in h["Ulimits"]
    assert cfgbody["Cmd"][:4] == ["python", "-m", "pipeline.sandbox_probe", "probe"] and "--decoy-name" in cfgbody["Cmd"]
    assert len(h["Mounts"]) == 1 and "docker.sock" not in json.dumps(cfgbody)
    assert not (root / "decoy").exists() and os.listdir(root) == []             # dọn sạch thư mục tạm và tệp mồi


def test_cli_probe_fails_when_report_shows_a_violation(tmp_path):
    def leak(r):
        r["net"]["interfaces"] = ["eth0", "lo"]

    with fake_docker(on_start=writes_probe_report(leak)) as (sock, st):
        rc, out = run_cli(sock, "probe", "--root", str(tmp_path), "--host-root", str(tmp_path))
    assert rc == 1 and "KHÔNG ĐẠT: giao diện mạng" in out and "CÁCH LY (ENGINE API): KHÔNG ĐẠT" in out


def test_cli_probe_fails_when_no_report_is_written(tmp_path):
    with fake_docker(exit_code=1) as (sock, st):
        rc, out = run_cli(sock, "probe", "--root", str(tmp_path), "--host-root", str(tmp_path))
    assert rc == 1 and "không đọc được report.json" in out


def test_cli_memhog_requires_137_and_oomkilled(tmp_path):
    with fake_docker(exit_code=137, oom=True) as (sock, st):
        rc, out = run_cli(sock, "memhog", "--root", str(tmp_path), "--host-root", str(tmp_path))
        assert rc == 0 and "GIỚI HẠN RAM (ENGINE API): ĐẠT" in out
        assert st.configs["c000000000001"]["HostConfig"]["Memory"] == 256 * MiB
    with fake_docker(exit_code=3, oom=False) as (sock, st):                      # mã 3 = không bị giới hạn
        rc, out = run_cli(sock, "memhog", "--root", str(tmp_path), "--host-root", str(tmp_path))
        assert rc == 1 and "KHÔNG ĐẠT" in out
    with fake_docker(exit_code=137, oom=False) as (sock, st):                    # 137 nhưng Docker không báo OOMKilled
        assert run_cli(sock, "memhog", "--root", str(tmp_path), "--host-root", str(tmp_path))[0] == 1
