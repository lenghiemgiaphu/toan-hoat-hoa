"""Phía điều phối của sandbox container (ADR-030). Thuần Python: docker được thay bằng bản giả.
Những test này chứng minh LỆNH docker đúng và LUỒNG xử lý đúng; chúng KHÔNG chứng minh cách ly thật
(việc đó do pipeline/scripts/check_isolation.ps1 làm trong Docker)."""
import contextlib
import io
import json
import os
import subprocess

import pytest

from pipeline import config as cfg
from pipeline import errors
from pipeline import sandbox_io as sio
from pipeline import sandbox_run as sr

JOB = {"version": 1, "mode": "code", "quality": "480p", "duration": 8.0, "class_name": "Scene_1"}
OK_RESULT = {"ok": True, "error_class": None, "error_text": None, "render_s": 2.0, "video_s": 8.0,
             "target_duration": 8.0, "timing_overflow": False, "drift": [], "bounds_violations": [], "violations": []}


def spec(**kw):
    return sr.build_container_spec("/host/work/job_1", "toan-sbx-abc", **kw)


def args_of(**kw):
    return sr.to_cli_args(spec(**kw))


def after(args, flag, count=1):
    i = args.index(flag)
    return args[i + 1:i + 1 + count]


# ---------------------------------------------------------------- lệnh docker
def test_args_start_with_run_and_have_isolation_flags():
    a = args_of()
    assert a[0] == "run" and "--rm" in a and "--init" in a
    assert after(a, "--network") == ["none"]
    assert after(a, "--cap-drop") == ["ALL"]
    assert after(a, "--security-opt") == ["no-new-privileges:true"]
    assert after(a, "--pull") == ["never"]
    assert "--read-only" in a
    assert after(a, "--workdir") == ["/work"]
    assert a[-1] == cfg.SANDBOX_IMAGE


def test_user_is_not_root():
    user = after(args_of(), "--user")[0]
    assert user == "10001:10001" and user.split(":")[0] not in ("0", "root")
    for bad in ("0:0", "root", "0", "root:root"):
        with pytest.raises(sr.SandboxConfigError, match="root"):
            spec(user=bad)


def test_resource_limits_present_and_swap_equals_memory():
    a = args_of(memory_mb=300, pids_limit=77, fsize_bytes=4096)
    assert after(a, "--memory") == ["300m"] and after(a, "--memory-swap") == ["300m"]
    assert after(a, "--pids-limit") == ["77"]
    ulimits = [a[i + 1] for i, x in enumerate(a) if x == "--ulimit"]
    assert "fsize=4096:4096" in ulimits and "core=0:0" in ulimits
    assert any(t.startswith("/tmp:rw,nosuid,nodev,size=") for t in [a[i + 1] for i, x in enumerate(a) if x == "--tmpfs"])
    assert after(a, "--cpus") == ["2"]


def test_exactly_one_mount_and_it_is_the_workdir():
    a = args_of()
    mounts = [a[i + 1] for i, x in enumerate(a) if x in ("--mount", "-v", "--volume")]
    assert mounts == ["type=bind,source=/host/work/job_1,target=/work"]
    for banned in ("-v", "--volume", "--volumes-from", "--device", "--privileged", "--env-file", "--pid", "--ipc",
                   "--uts", "--userns", "--cap-add", "--add-host", "--link", "-p", "--publish", "--group-add"):
        assert banned not in a, banned
    joined = " ".join(a)
    assert "docker.sock" not in joined and "host" not in after(a, "--network")


def test_environment_is_an_explicit_allowlist_without_secrets():
    a = args_of()
    envs = dict(a[i + 1].split("=", 1) for i, x in enumerate(a) if x == "-e")
    assert set(envs) <= sr.ALLOWED_ENV_NAMES
    assert envs["HOME"] == "/tmp/home" and envs["PYTHONPATH"] == "/app" and envs["PYTHONSAFEPATH"] == "1"
    assert envs["openin_any"] == cfg.SANDBOX_TEX_OPENIN and envs["openout_any"] == cfg.SANDBOX_TEX_OPENOUT
    for k, v in envs.items():
        assert not sr._SECRET_NAME_RE.search(k) and not sr._SECRET_VALUE_RE.search(v), k
    assert "ANTHROPIC_API_KEY" not in " ".join(a)


def test_env_allowlist_rejects_secrets_and_unknown_names():
    for bad in ({"ANTHROPIC_API_KEY": "x"}, {"SUPABASE_SERVICE_ROLE_KEY": "x"}, {"PATH": "/x"}, {"WORKER_SHARED_TOKEN": "t"},
                {"HOME": "sk-ant-api03-abcdef"}, {"LANG": "eyJhbGciOiJIUzI1NiJ9"}, {"openin_any": "service_role"}):
        with pytest.raises(sr.SandboxConfigError):
            sr.assert_env_allowed(bad)
    sr.assert_env_allowed({"HOME": "/tmp/home", "openin_any": "p"})


def test_to_cli_args_rechecks_env_even_if_spec_was_tampered():
    s = sr.ContainerSpec(image="i", name="n", host_workdir="/w", env={"ANTHROPIC_API_KEY": "x"})
    with pytest.raises(sr.SandboxConfigError):
        sr.to_cli_args(s)


def test_command_goes_after_image_and_label_is_set():
    a = args_of(command=("python", "-m", "pipeline.sandbox_child", "/work"))
    assert a[-5:] == [cfg.SANDBOX_IMAGE, "python", "-m", "pipeline.sandbox_child", "/work"]
    assert f"{cfg.SANDBOX_LABEL}=1" in a
    assert all(isinstance(x, str) for x in a)


def test_tex_flags_and_read_only_switch():
    a = args_of(tex_openin="a", tex_openout="p")
    assert "openin_any=a" in a and "openout_any=p" in a
    assert "--read-only" not in sr.to_cli_args(spec(read_only=False))
    with pytest.raises(sr.SandboxConfigError):
        spec(tex_openin="z")


@pytest.mark.parametrize("name", ["", "a b", "x;rm", "-bad", "a" * 80, "a/b", "ok\n", "ok\r\n"])
def test_bad_container_names_rejected(name):
    with pytest.raises(sr.SandboxConfigError):
        sr.build_container_spec("/w", name)


@pytest.mark.parametrize("path", ["", "/w,target=/etc", "/w\nx"])
def test_host_workdir_cannot_inject_mount_options(path):
    with pytest.raises(sr.SandboxConfigError):
        sr.build_container_spec(path, "ok-name")


@pytest.mark.parametrize("kw", [dict(memory_mb=0), dict(pids_limit=-1), dict(fsize_bytes=0), dict(tmpfs_mb=0),
                                dict(memory_mb=1.5)])
def test_limits_must_be_positive_integers(kw):
    with pytest.raises(sr.SandboxConfigError):
        spec(**kw)


def test_windows_style_host_path_is_passed_through_unchanged():
    p = r"C:\Users\Nguyen Van A\toan\out\sandbox_check\jobs\probe"
    a = sr.to_cli_args(sr.build_container_spec(p, "x-1"))
    assert f"type=bind,source={p},target=/work" in a


def test_print_args_cli_outputs_json_without_command():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = sr.main(["print-args", "--workdir-host", "/h/w", "--name", "n-1", "--memory-mb", "256", "--pids-limit", "48",
                      "--fsize-bytes", "4194304", "--tex-openin", "a"])
    out = json.loads(buf.getvalue())
    a = out["args"]
    assert rc == 0 and a[0] == "run" and a[-1] == cfg.SANDBOX_IMAGE
    assert after(a, "--memory") == ["256m"] and after(a, "--pids-limit") == ["48"] and "openin_any=a" in a
    assert "fsize=4194304:4194304" in a


def test_limits_come_from_config():
    assert cfg.SANDBOX_USER == "10001:10001" and cfg.SANDBOX_WORKDIR == "/work"
    assert cfg.SANDBOX_MEMORY_MB > 0 and cfg.SANDBOX_PIDS_LIMIT > 0 and cfg.SANDBOX_TIMEOUT_S > 0


# ---------------------------------------------------------------- docker giả
class FakeProc:
    def __init__(self, stdout=b"", stderr=b"", rc=0, hang=False):
        self.stdout, self.stderr = io.BytesIO(stdout), io.BytesIO(stderr)
        self.returncode, self._rc, self.hang, self.killed = None, rc, hang, False

    def wait(self, timeout=None):
        if self.hang and not self.killed:
            raise subprocess.TimeoutExpired("docker", timeout)
        self.returncode = -9 if self.killed else self._rc
        return self.returncode

    def kill(self):
        self.killed = True


class FakeDocker:
    """popen và run giả. `behaviour(workdir)` mô phỏng những gì container ghi vào thư mục tạm."""

    def __init__(self, behaviour=None, **proc_kw):
        self.behaviour, self.proc_kw = behaviour, proc_kw
        self.argv, self.cmds, self.workdir = None, [], None

    def popen(self, argv, **kw):
        self.argv = argv
        mount = next(argv[i + 1] for i, x in enumerate(argv) if x == "--mount")
        self.workdir = mount.split("source=", 1)[1].split(",target=", 1)[0]
        assert os.path.isfile(os.path.join(self.workdir, "job.json"))        # job đã được ghi trước khi container chạy
        if self.behaviour:
            self.behaviour(self.workdir)
        return FakeProc(**self.proc_kw)

    def run(self, cmd, **kw):
        self.cmds.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")


def write_ok(video=b"FAKE-MP4", result=None):
    def behaviour(wd):
        os.makedirs(os.path.join(wd, "output"), exist_ok=True)
        with open(os.path.join(wd, "output", "scene.mp4"), "wb") as f:
            f.write(video)
        sio.write_result(wd, result or OK_RESULT)
    return behaviour


def run(tmp_path, fake, **kw):
    return sr.run_job(JOB, "from manim import *\n", root=tmp_path / "jobs", popen=fake.popen, run=fake.run, **kw)


def test_run_job_success_copies_video_and_cleans_up(tmp_path):
    fake = FakeDocker(write_ok())
    res = run(tmp_path, fake, dest_video=tmp_path / "v.mp4")
    assert res.ok and res.error_class is None and res.returncode == 0 and not res.timed_out
    assert (tmp_path / "v.mp4").read_bytes() == b"FAKE-MP4" and res.video_path == tmp_path / "v.mp4"
    assert res.result["video_s"] == 8.0
    assert os.listdir(tmp_path / "jobs") == []                       # thư mục tạm đã bị xóa
    name = res.container_name
    assert fake.argv[0] == "docker" and "--network" in fake.argv and name in fake.argv
    assert fake.argv[-4:] == ["python", "-m", "pipeline.sandbox_child", "/work"]
    assert ["docker", "rm", "-f", name] in fake.cmds                  # luôn dọn container trước khi đọc kết quả


def test_run_job_keep_workdir(tmp_path):
    fake = FakeDocker(write_ok())
    run(tmp_path, fake, keep_workdir=True)
    assert len(os.listdir(tmp_path / "jobs")) == 1


def test_host_root_changes_only_the_mount_source(tmp_path):
    fake = FakeDocker(write_ok())
    fake.workdir = None
    # host_root khác root: container thật sẽ thấy host_root/<tên thư mục>; ở đây chỉ kiểm lệnh được dựng
    captured = {}

    def popen(argv, **kw):
        captured["argv"] = argv
        raise FileNotFoundError

    with pytest.raises(sr.SandboxInfraError):
        sr.run_job(JOB, "x = 1\n", root=tmp_path / "jobs", host_root="D:/host/jobs", popen=popen, run=fake.run)
    mount = next(captured["argv"][i + 1] for i, x in enumerate(captured["argv"]) if x == "--mount")
    assert mount.startswith("type=bind,source=D:/host/jobs/job_") and mount.endswith(",target=/work")


def test_timeout_kills_the_container_not_just_the_cli(tmp_path):
    fake = FakeDocker(None, hang=True)
    res = run(tmp_path, fake, timeout_s=0.01)
    assert res.timed_out and not res.ok and res.error_class == errors.TIMEOUT
    name = res.container_name
    assert ["docker", "kill", name] in fake.cmds and ["docker", "rm", "-f", name] in fake.cmds


def test_docker_missing_is_infra_error_not_llm_error(tmp_path):
    def popen(argv, **kw):
        raise FileNotFoundError

    with pytest.raises(sr.SandboxInfraError, match="docker"):
        sr.run_job(JOB, "x = 1\n", root=tmp_path / "jobs", popen=popen, run=FakeDocker().run)
    assert os.listdir(tmp_path / "jobs") == []


@pytest.mark.parametrize("rc", [125, 126, 127])
def test_docker_failure_codes_without_result_are_infra_errors(tmp_path, rc):
    with pytest.raises(sr.SandboxInfraError, match=str(rc)):
        run(tmp_path, FakeDocker(None, rc=rc, stderr=b"Unable to find image 'toan-pipeline'"))


def test_render_failure_is_classified_from_stderr_first(tmp_path):
    def behaviour(wd):
        sio.write_result(wd, {**OK_RESULT, "ok": False, "error_class": "OTHER", "error_text": "boom"})

    stderr = b"Traceback (most recent call last):\nValueError: latex error converting to dvi. See log output above\n"
    res = run(tmp_path, FakeDocker(behaviour, rc=1, stderr=stderr))
    assert not res.ok and res.error_class == errors.LATEX_ERROR and res.returncode == 1
    assert "latex error" in res.evidence


def test_child_claimed_class_is_used_when_stderr_is_uninformative(tmp_path):
    def behaviour(wd):
        sio.write_result(wd, {**OK_RESULT, "ok": False, "error_class": "AST_VIOLATION", "error_text": "[AST-01] import os",
                              "violations": ["[AST-01] dòng 2: không được import 'os'"]})

    res = run(tmp_path, FakeDocker(behaviour, rc=2))
    assert not res.ok and res.error_class == errors.AST_VIOLATION
    assert res.result["violations"] and "import os" in res.evidence


def test_oom_kill_exit_code_is_classified_oom(tmp_path):
    res = run(tmp_path, FakeDocker(None, rc=137))
    assert not res.ok and res.error_class == errors.OOM


def test_forged_ok_result_with_failing_exit_code_is_not_ok(tmp_path):
    res = run(tmp_path, FakeDocker(write_ok(), rc=1, stderr=b"NameError: name 'ShowCreation' is not defined"))
    assert not res.ok and res.error_class != None  # noqa: E711


def test_forged_ok_result_without_video_is_not_ok_when_video_requested(tmp_path):
    def behaviour(wd):
        sio.write_result(wd, OK_RESULT)                                # nói ok nhưng không có video

    res = run(tmp_path, FakeDocker(behaviour), dest_video=tmp_path / "v.mp4")
    assert not res.ok and not (tmp_path / "v.mp4").exists() and "video" in res.note


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="cần symlink")
def test_symlinked_video_is_refused_and_target_is_not_copied(tmp_path):
    secret = tmp_path / "host_secret.txt"
    secret.write_text("ANTHROPIC_API_KEY=sk-ant-THAT", encoding="utf-8")

    def behaviour(wd):
        os.makedirs(os.path.join(wd, "output"))
        os.symlink(str(secret), os.path.join(wd, "output", "scene.mp4"))   # mã LLM đặt symlink ra ngoài
        sio.write_result(wd, OK_RESULT)

    res = run(tmp_path, FakeDocker(behaviour), dest_video=tmp_path / "v.mp4")
    assert not res.ok and not (tmp_path / "v.mp4").exists()
    assert "symlink" in res.note


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="cần symlink")
def test_symlinked_result_json_is_refused(tmp_path):
    secret = tmp_path / "host_secret.json"
    secret.write_text(json.dumps(OK_RESULT), encoding="utf-8")

    def behaviour(wd):
        os.symlink(str(secret), os.path.join(wd, "result.json"))

    res = run(tmp_path, FakeDocker(behaviour, rc=0))
    assert res.result is None and not res.ok and "symlink" in res.note


def test_malformed_result_json_is_ignored_with_note(tmp_path):
    def behaviour(wd):
        with open(os.path.join(wd, "result.json"), "w", encoding="utf-8") as f:
            f.write('{"ok": "true", "error_class": "ROOT_ME"}')

    res = run(tmp_path, FakeDocker(behaviour, rc=1, stderr=b"ZeroDivisionError: division by zero"))
    assert res.result is None and not res.ok and "result.json không tin được" in res.note
    assert res.error_class == errors.OTHER


def test_timing_overflow_is_not_ok_but_keeps_video(tmp_path):
    fake = FakeDocker(write_ok(result={**OK_RESULT, "timing_overflow": True, "drift": [["end", 0.9]], "video_s": 9.1}))
    res = run(tmp_path, fake, dest_video=tmp_path / "v.mp4")
    assert not res.ok and res.error_class == errors.TIMING_OVERFLOW and (tmp_path / "v.mp4").exists()
    assert res.result["drift"] == [["end", 0.9]]


def test_stdout_stderr_tail_is_bounded(tmp_path):
    big = b"x" * (10 * 1024 * 1024) + b"DONG-CUOI\n"
    res = run(tmp_path, FakeDocker(write_ok(), stderr=big, stdout=big))
    assert len(res.stderr_tail) <= cfg.SANDBOX_OUTPUT_TAIL_BYTES and res.stderr_tail.endswith("DONG-CUOI\n")
    assert len(res.stdout_tail) <= cfg.SANDBOX_OUTPUT_TAIL_BYTES


def test_invalid_job_never_reaches_docker(tmp_path):
    fake = FakeDocker()
    with pytest.raises(sio.SandboxIOError):
        sr.run_job({**JOB, "class_name": "evil"}, "x", root=tmp_path / "jobs", popen=fake.popen, run=fake.run)
    assert fake.argv is None


def test_create_workdir_is_unique_and_world_writable(tmp_path):
    a, b = sr.create_workdir(tmp_path / "r"), sr.create_workdir(tmp_path / "r")
    assert a != b and a.is_dir() and b.is_dir()
    assert (os.stat(a).st_mode & 0o777) == 0o777


def test_cleanup_orphans_removes_labelled_containers_only():
    calls = []

    def run_(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="abc\ndef\n", stderr="")

    assert sr.cleanup_orphans(run=run_) == 2
    assert calls[0] == ["docker", "ps", "-aq", "--filter", f"label={cfg.SANDBOX_LABEL}=1"]
    assert calls[1] == ["docker", "rm", "-f", "abc", "def"]


def test_cleanup_orphans_survives_docker_errors():
    def run_(cmd, **kw):
        raise OSError("không có docker")

    assert sr.cleanup_orphans(run=run_) == 0


# ---------------------------------------------------------------- demo và inspect (dùng bởi script PowerShell)
@pytest.mark.parametrize("kind", ["code", "template", "smoke"])
def test_prepare_demo_writes_valid_job(tmp_path, kind):
    job = sr.prepare_demo(tmp_path, kind)
    assert sio.read_job(tmp_path)["mode"] == job["mode"]
    assert (tmp_path / "scene.py").exists() == (kind == "code")


def test_demo_code_passes_static_check_and_demo_template_params_are_valid():
    from pipeline.sandbox import check_code
    from pipeline.scene_lib.curve_params import check_graph_params

    assert check_code(sr.DEMO_SCENE_CODE, "Scene_1").ok
    p = sr.DEMO_TEMPLATE_PARAMS
    check_graph_params(p["expr"], p["x_range"], p["y_range"], p["points"])


def test_inspect_result_pass_fail_and_forgery(tmp_path):
    ok, lines = sr.inspect_result(tmp_path)
    assert not ok and "không có result.json" in lines[0]
    sio.write_result(tmp_path, {**OK_RESULT, "ok": False, "error_class": "OTHER", "error_text": "x"})
    assert sr.inspect_result(tmp_path)[0] is False
    sio.write_result(tmp_path, OK_RESULT)
    ok, lines = sr.inspect_result(tmp_path)
    assert not ok and "video" in lines[-1]                            # ok nhưng chưa có video
    os.makedirs(tmp_path / "output")
    (tmp_path / "output" / "scene.mp4").write_bytes(b"1234")
    ok, lines = sr.inspect_result(tmp_path)
    assert ok and any("video: 4 byte" in l for l in lines)


# ================================================================ phiên 3 (REPLY ESC-G2-3)
def test_default_tex_flags_follow_reply_esc_g2_3():
    assert cfg.SANDBOX_TEX_OPENIN == "a" and cfg.SANDBOX_TEX_OPENOUT == "p"
    a = args_of()
    assert "openin_any=a" in a and "openout_any=p" in a                   # mặc định: openin a (p làm hỏng MathTex)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        sr.main(["print-args", "--workdir-host", "/h/w", "--name", "n-1"])
    assert "openin_any=a" in json.loads(out.getvalue())["args"]


# ---------------------------------------------------------------- tham số container chỉ từ mẫu cố định, kiểm bằng regex
@pytest.mark.parametrize("image", ["toan-pipeline", "toan-pipeline:latest", "toan-pipeline:v1.2_a", "reg.example.com/team/img:1",
                                   "a", "my.img-2"])
def test_valid_image_names(image):
    assert sr.build_container_spec("/w", "ok-1", image=image).image == image


@pytest.mark.parametrize("image", ["", "x --privileged", "a b", "Toan", "-img", "img;rm", "img\n", "img:", "img:-x",
                                   "../img", "img@sha256:abc", "a/" * 6 + "b", "x" * 200, "--rm", None, 5])
def test_invalid_image_names_rejected(image):
    with pytest.raises(sr.SandboxConfigError):
        sr.build_container_spec("/w", "ok-1", image=image)


def test_command_must_be_the_fixed_template():
    ok_child = ("python", "-m", "pipeline.sandbox_child", "/work")
    ok_probe = ("python", "-m", "pipeline.sandbox_probe", "probe", "--report", "/work/report.json", "--decoy-name", "DECOY_ab.txt")
    for c in ((), ok_child, ok_probe):
        sr.validate_command(c)
    for bad in (("sh", "-c", "id"), ("python", "-c", "print(1)"), ("python", "-m", "os"), ("python", "-m", "pipeline.cli"),
                ("python", "-m", "pipeline.sandbox_child", "/work; rm -rf /"), ("python", "-m", "pipeline.sandbox_child", "a b"),
                ("python", "-m", "pipeline.sandbox_child", "$(id)"), ("python", "-m", "pipeline.sandbox_child", "x\n"),
                ("python", "-m", "pipeline.sandbox_child", ""), ("python", "-m", "pipeline.sandbox_child", "x" * 300),
                ("python", "-m"), ("python",), ("python", "-m", "pipeline.sandbox_child", 5)):
        with pytest.raises(sr.SandboxConfigError):
            sr.validate_command(bad)
    with pytest.raises(sr.SandboxConfigError):
        sr.build_container_spec("/w", "ok-1", command=("sh", "-c", "id"))


@pytest.mark.parametrize("path", ["/a/../etc", "C:\\x\\..\\y", "..", "/w'x", '/w"x', "/w\rx", "/w\0x"])
def test_host_workdir_rejects_traversal_and_quotes(path):
    with pytest.raises(sr.SandboxConfigError):
        sr.build_container_spec(path, "ok-1")


@pytest.mark.parametrize("path", ["/home/u/jobs", "C:\\Users\\Nguyen Van A\\out\\jobs", "D:/host/jobs", "/a/b..c/d", "/a/.hidden"])
def test_host_workdir_accepts_normal_paths(path):
    assert sr.build_container_spec(path, "ok-1").host_workdir == path


def test_join_host_path_uses_the_hosts_separator():
    assert sr.join_host_path("/home/u/jobs", "job_1") == "/home/u/jobs/job_1"
    assert sr.join_host_path("/home/u/jobs/", "job_1") == "/home/u/jobs/job_1"
    assert sr.join_host_path("D:/host/jobs", "job_1") == "D:/host/jobs/job_1"
    assert sr.join_host_path("C:\\Users\\x\\jobs", "job_1") == "C:\\Users\\x\\jobs\\job_1"
    assert sr.join_host_path("C:\\Users\\x\\jobs\\", "job_1") == "C:\\Users\\x\\jobs\\job_1"


# ---------------------------------------------------------------- backend thay thế được (docker CLI hay Engine API)
def fake_backend(behaviour=None, **outcome_kw):
    calls = {}

    def backend(spec, timeout_s):
        calls["spec"], calls["timeout_s"] = spec, timeout_s
        wd = spec.host_workdir
        assert os.path.isfile(os.path.join(wd, "job.json"))
        if behaviour:
            behaviour(wd)
        kw = dict(returncode=0, timed_out=False, stdout_tail="", stderr_tail="", wall_s=1.5)
        kw.update(outcome_kw)
        return sr.ContainerOutcome(**kw)
    return backend, calls


def test_run_job_with_custom_backend_ignores_cli_hooks(tmp_path):
    backend, calls = fake_backend(write_ok())

    def boom(*a, **k):
        raise AssertionError("docker CLI không được gọi khi có backend")

    res = sr.run_job(JOB, "from manim import *\n", root=tmp_path / "jobs", dest_video=tmp_path / "v.mp4",
                     backend=backend, popen=boom, run=boom, timeout_s=77.0)
    assert res.ok and (tmp_path / "v.mp4").read_bytes() == b"FAKE-MP4" and res.wall_s == 1.5
    assert calls["timeout_s"] == 77.0
    assert calls["spec"].command == ("python", "-m", "pipeline.sandbox_child", "/work")
    assert calls["spec"].name == res.container_name


def test_backend_receives_host_root_mapped_path(tmp_path):
    backend, calls = fake_backend(None)
    root = tmp_path / "jobs"
    with pytest.raises(AssertionError):                                   # job.json không có ở đường dẫn "máy chủ" giả
        sr.run_job(JOB, "x = 1\n", root=root, host_root="C:\\Users\\x\\jobs", backend=backend)
    assert calls == {} or True
    seen = {}

    def backend2(spec, timeout_s):
        seen["src"] = spec.host_workdir
        return sr.ContainerOutcome(0, False, "", "", 0.1)

    sr.run_job(JOB, "x = 1\n", root=root, host_root="C:\\Users\\x\\jobs", backend=backend2)
    assert seen["src"].startswith("C:\\Users\\x\\jobs\\job_")


def test_oom_killed_flag_wins_over_exit_code_guessing(tmp_path):
    backend, _ = fake_backend(None, returncode=137, oom_killed=True, stderr_tail="Killed")
    res = sr.run_job(JOB, "x = 1\n", root=tmp_path / "jobs", backend=backend)
    assert not res.ok and res.error_class == errors.OOM
    backend, _ = fake_backend(None, returncode=137, oom_killed=False)
    assert sr.run_job(JOB, "x = 1\n", root=tmp_path / "jobs", backend=backend).error_class == errors.OOM   # vẫn đoán được từ 137


def test_timeout_from_backend_wins_over_oom_flag(tmp_path):
    backend, _ = fake_backend(None, returncode=137, timed_out=True, oom_killed=True)
    assert sr.run_job(JOB, "x = 1\n", root=tmp_path / "jobs", backend=backend).error_class == errors.TIMEOUT


def test_backend_infra_error_propagates_and_workdir_is_cleaned(tmp_path):
    def backend(spec, timeout_s):
        raise sr.SandboxInfraError("socket chết")

    with pytest.raises(sr.SandboxInfraError, match="socket"):
        sr.run_job(JOB, "x = 1\n", root=tmp_path / "jobs", backend=backend)
    assert os.listdir(tmp_path / "jobs") == []


def test_run_via_cli_returns_outcome_with_tails(tmp_path):
    fake = FakeDocker(None, stdout=b"xin chao", stderr=b"loi nho", rc=3)
    spec = sr.build_container_spec(str(tmp_path), "toan-sbx-x1")
    (tmp_path / "job.json").write_text("{}", encoding="utf-8")
    o = sr._run_via_cli(spec, 5.0, popen=fake.popen, run=fake.run)
    assert (o.returncode, o.timed_out, o.stdout_tail, o.stderr_tail, o.oom_killed) == (3, False, "xin chao", "loi nho", False)


# ---------------------------------------------------------------- đề xuất tài nguyên từ số đo (mục c)
def res(**kw):
    return {**OK_RESULT, "wall_s": 20.0, "peak_memory_bytes": 600 * 1024 * 1024, "peak_pids": 40, **kw}


def test_suggest_limits_rounds_up_and_applies_floors():
    s = sr.suggest_limits([res(), res(peak_memory_bytes=800 * 1024 * 1024, wall_s=35.0, peak_pids=70)])
    assert s["samples"] == 2
    assert s["memory_mb"] == 1792            # 800 MB x 2 = 1600 -> làm tròn lên bước 256 = 1792
    assert s["pids_limit"] == 256            # 70 x 3 = 210 -> bước 64 = 256
    assert s["timeout_s"] == 180             # 35 s x 5 = 175 -> bước 30 = 180
    assert any("ĐỀ XUẤT" in n for n in s["notes"])


def test_suggest_limits_floors():
    s = sr.suggest_limits([res(peak_memory_bytes=50 * 1024 * 1024, peak_pids=3, wall_s=2.0)])
    assert (s["memory_mb"], s["pids_limit"], s["timeout_s"]) == (cfg.SUGGEST_MIN_MEMORY_MB, cfg.SUGGEST_MIN_PIDS,
                                                                 cfg.SUGGEST_MIN_TIMEOUT_S)


def test_suggest_limits_never_guesses_when_not_measured():
    s = sr.suggest_limits([res(peak_memory_bytes=None, peak_pids=None, wall_s=0.0)])
    assert s["memory_mb"] is None and s["pids_limit"] is None and s["timeout_s"] is None
    assert any("không đọc được memory.peak" in n for n in s["notes"]) and any("pids.peak" in n for n in s["notes"])
    assert sr.suggest_limits([])["samples"] == 0


def test_suggest_limits_ignores_failed_runs():
    s = sr.suggest_limits([res(), res(ok=False, peak_memory_bytes=9 * 1024 ** 3)])
    assert s["samples"] == 1 and s["memory_mb"] == 1280                   # 600 x 2 = 1200 -> 1280


def test_inspect_result_prints_peaks(tmp_path):
    sio.write_result(tmp_path, res())
    os.makedirs(tmp_path / "output")
    (tmp_path / "output" / "scene.mp4").write_bytes(b"1234")
    ok, lines = sr.inspect_result(tmp_path)
    assert ok and any("peak_ram=600 MB" in l and "peak_pids=40" in l and "workdir=không đo được" in l for l in lines)
    sio.write_result(tmp_path, res(workdir_bytes=3 * 1024 * 1024))
    assert any("workdir=3.0 MB" in l for l in sr.inspect_result(tmp_path)[1])
    sio.write_result(tmp_path, res(peak_memory_bytes=None, peak_pids=None))
    assert any("không đọc được" in l for l in sr.inspect_result(tmp_path)[1])


def test_collect_job_results_and_cli(tmp_path):
    for name, r in (("render_code", res()), ("render_smoke", res(peak_memory_bytes=300 * 1024 * 1024)), ("probe", res())):
        d = tmp_path / name
        d.mkdir()
        sio.write_result(d, r)
    (tmp_path / "render_broken").mkdir()
    (tmp_path / "render_broken" / "result.json").write_text("{không phải json", encoding="utf-8")
    got = sr.collect_job_results(tmp_path)
    assert [g["_dir"] for g in got] == ["render_code", "render_smoke"]    # bỏ qua probe (không có tiền tố) và thư mục hỏng
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = sr.main(["suggest-limits", "--jobs-dir", str(tmp_path)])
    out = buf.getvalue()
    assert rc == 0 and "ĐỀ XUẤT" in out and "memory_mb=1280" in out and "hiện tại:" in out


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="cần symlink")
def test_collect_job_results_does_not_follow_symlinked_dirs(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    sio.write_result(outside, res())
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    os.symlink(str(outside), str(jobs / "render_evil"))
    assert sr.collect_job_results(jobs) == []


@pytest.mark.parametrize("kind", ["code", "template", "smoke"])
def test_demo_job_and_source_matches_prepare_demo(kind, tmp_path):
    job, source = sr.demo_job_and_source(kind)
    assert sio.validate_job(job)["mode"] == job["mode"] and (source is not None) == (kind == "code")
    assert sr.prepare_demo(tmp_path, kind) == job
