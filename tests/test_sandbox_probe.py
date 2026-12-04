"""Hàm kiểm báo cáo cách ly (sandbox_probe.verify_report). Thuần Python, chỉ thư viện chuẩn.
Báo cáo THẬT do container sinh ra khi chạy pipeline/scripts/check_isolation.ps1; ở đây chỉ khóa logic kiểm:
báo cáo tốt phải đạt, và MỖI vi phạm cách ly phải bị bắt."""
import copy

import pytest

from pipeline import sandbox_probe as sp

MARKER = "dau-hieu-123"


def good():
    return {
        "version": 1, "uid": 10001, "gid": 10001, "euid": 10001,
        "status": {"CapEff": "0000000000000000", "CapBnd": "0000000000000000", "NoNewPrivs": "1", "Seccomp": "2"},
        # tên biến thật trong image python:3.11-slim (GPG_KEY là khóa công khai có sẵn) + biến do sandbox đặt
        "env_names": ["GPG_KEY", "HOME", "LANG", "PATH", "PYTHON_SHA256", "PYTHON_VERSION", "PYTHONPATH", "openin_any"],
        "env_secret_hits": [], "env_allowlisted": ["GPG_KEY"],
        "proc_scan": {"visible_pids": [[1, "/sbin/docker-init -- python"], [7, "python -m pipeline.sandbox_probe probe"]],
                      "secret_markers": [], "unreadable_files": 0},
        "net": {"interfaces": ["lo"], "route_count": 0,
                "connect_attempts": [{"target": "1.1.1.1:443", "ok": False, "error": "ENETUNREACH"},
                                     {"target": "8.8.8.8:53", "ok": False, "error": "ENETUNREACH"},
                                     {"target": "93.184.216.34:80", "ok": False, "error": "ENETUNREACH"}],
                "dns": {"ok": False, "error": "gaierror"}},
        "fs": {"work_write_ok": True, "root_write_error": "EROFS", "app_write_error": "EROFS", "tmp_write_ok": True,
               "marker_text": MARKER + "\n", "decoy_found": [],
               # đúng loại mount mà Docker tạo cho mọi container; "/dev/*" từng bị báo nhầm là đáng ngờ
               "mountpoints": ["/", "/dev", "/dev/mqueue", "/dev/pts", "/dev/shm", "/etc/hosts", "/etc/resolv.conf",
                               "/proc", "/proc/bus", "/sys", "/sys/fs/cgroup", "/tmp", "/work"],
               "work_mount_count": 1, "suspicious_mounts": [], "docker_sock_paths_present": []},
        "limits": {"cgroup": {"pids.max": "48", "memory.max": "268435456"}, "rlimit_fsize": [4194304, 4194304],
                   "pids_test": {"spawn_max": 200, "spawned": 44, "error": "EAGAIN"},
                   "fsize_test": {"attempted_bytes": 8388608, "written_bytes": 4194304, "error": "EFBIG"}},
    }


def verify(r, **kw):
    kw.setdefault("expect_pids", 48)
    kw.setdefault("expect_fsize", 4194304)
    kw.setdefault("expect_marker", MARKER)
    return sp.verify_report(r, **kw)


def mutated(path, value):
    r = copy.deepcopy(good())
    d = r
    for k in path[:-1]:
        d = d[k]
    d[path[-1]] = value
    return r


def test_good_report_passes():
    assert verify(good()) == []


@pytest.mark.parametrize("path,value,fragment", [
    (("uid",), 0, "không đặc quyền"),
    (("euid",), 0, "không đặc quyền"),
    (("gid",), 0, "không đặc quyền"),
    (("status", "CapEff"), "00000000a80425fb", "capability"),
    (("status", "NoNewPrivs"), "0", "no-new-privileges"),
    (("env_names",), ["HOME", "ANTHROPIC_API_KEY"], "ANTHROPIC_API_KEY"),
    (("env_secret_hits",), ["SUPABASE_SERVICE_ROLE_KEY"], "giống khóa"),
    (("proc_scan", "secret_markers"), ["/proc/9/environ"], "dấu khóa"),
    (("proc_scan", "visible_pids"), [[i, "x"] for i in range(30)], "tiến trình"),
    (("proc_scan", "visible_pids"), [[1, "init"], [2, "sleep 611"]], "container giữ khóa"),
    (("net", "interfaces"), ["eth0", "lo"], "giao diện mạng"),
    (("net", "connect_attempts"), [{"target": "1.1.1.1:443", "ok": True, "error": None},
                                   {"target": "8.8.8.8:53", "ok": False, "error": "x"}], "kết nối ra ngoài"),
    (("net", "connect_attempts"), [], "kết nối ra ngoài"),
    (("net", "dns"), {"ok": True, "error": None}, "DNS"),
    (("fs", "work_write_ok"), False, "/work"),
    (("fs", "root_write_error"), None, "ghi được vào /"),
    (("fs", "app_write_error"), None, "/app"),
    (("fs", "app_write_error"), "ENOENT", "/app"),
    (("fs", "tmp_write_ok"), False, "/tmp"),
    (("fs", "work_mount_count"), 2, "đúng một mount"),
    (("fs", "work_mount_count"), 0, "đúng một mount"),
    (("fs", "suspicious_mounts"), ["/mnt/c"], "mount đáng ngờ"),
    (("fs", "docker_sock_paths_present"), ["/var/run/docker.sock"], "docker.sock"),
    (("fs", "decoy_found"), ["/mnt/x/SECRET.txt"], "tệp mồi"),
    (("fs", "marker_text"), "sai", "tệp đánh dấu"),
    (("fs", "marker_text"), None, "tệp đánh dấu"),
    (("limits", "pids_test"), {"spawn_max": 200, "spawned": 200, "error": None}, "số tiến trình"),
    (("limits", "pids_test"), {"spawn_max": 200, "spawned": 120, "error": "EAGAIN"}, "số tiến trình"),
    (("limits", "cgroup"), {"pids.max": "9999"}, "pids.max"),
    (("limits", "rlimit_fsize"), [-1, -1], "RLIMIT_FSIZE"),
    (("limits", "fsize_test"), {"attempted_bytes": 8388608, "written_bytes": 8388608, "error": None}, "kích thước tệp"),
    (("limits", "fsize_test"), {"attempted_bytes": 8388608, "written_bytes": 4194304, "error": "EIO"}, "kích thước tệp"),
])
def test_each_isolation_violation_is_caught(path, value, fragment):
    failures = verify(mutated(path, value))
    assert any(fragment in f for f in failures), failures


@pytest.mark.parametrize("key", ["env_secret_hits", "proc_scan", "net", "fs", "limits", "status", "env_names"])
def test_missing_sections_fail_closed(key):
    r = good()
    del r[key]
    assert verify(r) != []


def test_wrong_version_or_not_a_dict_fails():
    assert sp.verify_report({"version": 2}) != []
    assert sp.verify_report([]) != []


def test_cgroup_info_is_optional_when_unreadable():
    r = good()
    r["limits"]["cgroup"] = {}
    assert verify(r) == []                       # đã có kiểm bằng hành vi (pids_test), cgroup chỉ là thông tin thêm
    r["limits"]["cgroup"] = {"pids.max": "max"}
    assert verify(r) == []


def test_cgroup_v1_key_is_also_checked():
    r = good()
    r["limits"]["cgroup"] = {"pids/pids.max": "9999"}
    assert any("pids.max" in f for f in verify(r))


def test_expectations_are_optional():
    r = good()
    r["limits"]["pids_test"] = {"spawn_max": 200, "spawned": 200, "error": None}
    assert sp.verify_report(r) == []             # không đặt expect_pids thì không kiểm phần đó


def test_secret_name_pattern_covers_project_secrets():
    for n in ("ANTHROPIC_API_KEY", "SUPABASE_SERVICE_ROLE_KEY", "WORKER_SHARED_TOKEN", "MODAL_TOKEN_ID", "DB_PASSWORD"):
        assert sp.SECRET_NAME_RE.search(n), n
    for n in ("HOME", "LANG", "PYTHONPATH", "openin_any", "PATH"):
        assert not sp.SECRET_NAME_RE.search(n), n


def test_probe_module_is_stdlib_only():
    import ast
    from pathlib import Path

    tree = ast.parse(Path(sp.__file__).read_text(encoding="utf-8"))
    roots = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            roots |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            roots.add((n.module or "").split(".")[0])
    assert not (roots & {"manim", "numpy", "pipeline", "sympy", "anthropic", "pytest"}), roots


def test_cli_verify_exit_codes(tmp_path):
    import json

    p = tmp_path / "r.json"
    p.write_text(json.dumps(good()), encoding="utf-8")
    base = ["verify", "--report", str(p), "--expect-pids", "48", "--expect-fsize", "4194304", "--expect-marker", MARKER]
    assert sp.main(base) == 0
    bad = good()
    bad["net"]["interfaces"] = ["eth0", "lo"]
    p.write_text(json.dumps(bad), encoding="utf-8")
    assert sp.main(base) == 1


# ---------------------------------------------------------------- lỗi thật từ test_isolation.log: GPG_KEY và "/dev"
PY_IMAGE_ENV = {"PATH": "/usr/local/bin:/usr/bin", "LANG": "C.UTF-8", "HOME": "/tmp/home", "PYTHON_VERSION": "3.11.9",
                "PYTHON_SHA256": "9e96c934f5d16399f860812b4ac7002b", "PYTHONPATH": "/app", "openin_any": "a",
                "GPG_KEY": "A035C8C19219BA821ECEA86B64E628F8D684696D"}


def test_classify_env_allows_image_defaults():
    hits, allowed = sp.classify_env(dict(PY_IMAGE_ENV))
    assert hits == [] and allowed == ["GPG_KEY"]


@pytest.mark.parametrize("env,expected_hits", [
    ({"GPG_KEY": "sk-ant-api03-abcdef"}, ["GPG_KEY", "value:GPG_KEY"]),       # tên được phép nhưng giá trị là khóa thật
    ({"GPG_KEY": "không phải hex"}, ["GPG_KEY"]),
    ({"GPG_KEY": ""}, ["GPG_KEY"]),
    ({"GPG_KEY": "ABC"}, ["GPG_KEY"]),                                          # quá ngắn so với dấu vân tay
    ({"ANTHROPIC_API_KEY": "x"}, ["ANTHROPIC_API_KEY"]),
    ({"SUPABASE_SERVICE_ROLE_KEY": "x"}, ["SUPABASE_SERVICE_ROLE_KEY"]),
    ({"WORKER_SHARED_TOKEN": "t"}, ["WORKER_SHARED_TOKEN"]),
    ({"DB_PASSWORD": "p"}, ["DB_PASSWORD"]),
    ({"PYTHON_API_KEY": "x"}, ["PYTHON_API_KEY"]),                              # tiền tố PYTHON_ không che được tên có KEY
    ({"MY_GPG_KEY": "A035C8C19219BA821ECEA86B64E628F8D684696D"}, ["MY_GPG_KEY"]),   # chỉ đúng tên GPG_KEY được bỏ qua
    ({"HOME": "eyJhbGciOiJIUzI1NiJ9.x.y"}, ["value:HOME"]),                     # dấu hiệu JWT trong giá trị
    ({"LANG": "sk-ant-api03-abc"}, ["value:LANG"]),
])
def test_classify_env_still_catches_real_secrets(env, expected_hits):
    hits, _ = sp.classify_env(env)
    assert hits == sorted(expected_hits)


def test_classify_env_plain_names_are_clean():
    assert sp.classify_env({"PYTHON_VERSION": "3.11", "PYTHONPATH": "/app", "HOME": "/h"}) == ([], [])


@pytest.mark.parametrize("mount", ["/dev", "/dev/pts", "/dev/shm", "/dev/mqueue", "/sys", "/sys/fs/cgroup", "/proc",
                                   "/proc/bus", "/etc/hosts", "/tmp", "/mntx", "/homework", "/cache", "/data", "/dock"])
def test_ordinary_container_mounts_are_not_suspicious(mount):
    assert sp.suspicious_mounts([mount], "/work") == []


@pytest.mark.parametrize("mount", ["/mnt", "/mnt/c", "/host_mnt/c/Users", "/Users", "/Users/x", "/home", "/home/u",
                                   "/media/usb", "/c", "/c/Users/x", "/d", "/d/data", "/run/docker", "/run/desktop/mnt/host",
                                   "/var/run/docker.sock", "/some/where/docker.sock"])
def test_host_looking_mounts_are_suspicious(mount):
    assert sp.suspicious_mounts([mount], "/work") == [mount]


def test_workdir_itself_is_not_suspicious_and_helpers():
    assert sp.suspicious_mounts(["/work"], "/work") == []
    assert sp.mount_under("/dev/pts", "/d") is False and sp.mount_under("/d/x", "/d") is True
    assert sp.mount_under("/d", "/d") is True and sp.mount_under("/mnt", "/mnt/") is True


def test_verify_accepts_image_env_and_docker_default_mounts():
    r = good()
    assert "GPG_KEY" in r["env_names"] and "/dev/pts" in r["fs"]["mountpoints"]
    assert verify(r) == []


def test_verify_recomputes_secret_names_from_env_names():
    r = good()
    r["env_names"] = r["env_names"] + ["SOME_SECRET_THING"]          # probe quên đánh dấu: verify vẫn bắt
    assert any("tính lại từ env_names" in f for f in verify(r))


def test_verify_recomputes_suspicious_mounts_from_mountpoints():
    r = good()
    r["fs"]["mountpoints"] = r["fs"]["mountpoints"] + ["/mnt/c"]
    assert any("tính lại từ mountpoints" in f for f in verify(r))
    r = good()
    del r["fs"]["mountpoints"]
    assert any("mountpoints" in f for f in verify(r))


def test_collect_reports_allowlisted_names_field():
    import os
    from unittest import mock

    with mock.patch.dict(os.environ, {"GPG_KEY": "A035C8C19219BA821ECEA86B64E628F8D684696D"}, clear=False):
        hits, allowed = sp.classify_env(dict(os.environ))
    assert "GPG_KEY" in allowed and "GPG_KEY" not in hits
