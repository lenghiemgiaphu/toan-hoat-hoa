"""Probe cách ly container sandbox (ADR-030). CHỈ dùng thư viện chuẩn (chạy được dù thiếu Manim).

Hai nửa:
  * `probe`  : chạy BÊN TRONG container sandbox, thu thập sự thật về môi trường nhìn từ trong ra, ghi report.json.
  * `verify` : chạy ở nơi bình thường, đối chiếu report với kỳ vọng và in ĐẠT/KHÔNG ĐẠT từng mục.
  * `memhog` : chạy bên trong container có giới hạn RAM; phải bị giết (mã thoát 137) trước khi chạm trần an toàn.

Điều chứng minh (khớp ADR-030): không thấy khóa API (biến môi trường, /proc của tiến trình khác), không mạng,
không đặc quyền, giới hạn số tiến trình và dung lượng tệp có tác dụng, chỉ thấy thư mục tạm được mount.
Phần RAM chứng minh bằng `memhog` (bị giết), phần mạng/khóa/ranh giới bằng `probe`; script PowerShell
pipeline/scripts/check_isolation.ps1 chạy cả hai và có thêm một container "giữ khóa" chạy song song để đối chứng.
"""
from __future__ import annotations

import argparse
import errno
import json
import os
import re
import socket
import subprocess
import sys
import time
from typing import Any, Optional

REPORT_VERSION = 1
EXPECTED_UID = 10001
SECRET_NAME_RE = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|ANTHROPIC|SUPABASE|MODAL|WORKER)", re.I)
SECRET_VALUE_MARKERS = (b"sk-ant-", b"eyJhbGci")        # tiền tố khóa Anthropic / JWT (Supabase)
KEYHOLDER_MARKER = "sleep 611"                           # lệnh của container "giữ khóa" trong script kiểm
DECOY_SCAN_DIRS = ("/mnt", "/home", "/media", "/srv", "/opt", "/root", "/run", "/Users", "/host_mnt", "/work")
SUSPICIOUS_MOUNT_PREFIXES = ("/mnt", "/host", "/host_mnt", "/Users", "/home", "/media", "/run/docker",
                             "/var/run/docker", "/run/desktop", "/c", "/d")   # so khớp theo THÀNH PHẦN đường dẫn (xem mount_under)
# Biến có sẵn trong image python:* và vô hại. GPG_KEY là khóa CÔNG KHAI của người phát hành Python (dấu vân tay hex),
# nên chỉ được bỏ qua khi giá trị đúng dạng hex; mọi giá trị khác vẫn bị coi là khóa bí mật.
IMAGE_ENV_EXACT_VALUE_RE = {"GPG_KEY": re.compile(r"^[0-9A-Fa-f]{16,64}$")}
IMAGE_ENV_PREFIXES = ("PYTHON_",)
DOCKER_SOCK_PATHS = ("/var/run/docker.sock", "/run/docker.sock", "/docker.sock")
CGROUP_FILES = ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/pids.max",
                "/sys/fs/cgroup/memory/memory.limit_in_bytes", "/sys/fs/cgroup/pids/pids.max")
BLOCKED_WRITE_ERRNOS = ("EROFS", "EACCES", "EPERM")


def _image_default_name(name: str) -> bool:
    """Tên nằm trong allowlist của image (chưa xét giá trị)."""
    if name in IMAGE_ENV_EXACT_VALUE_RE:
        return True
    return any(name.startswith(p) and not SECRET_NAME_RE.search(name[len(p):]) for p in IMAGE_ENV_PREFIXES)


def classify_env(environ: dict) -> tuple[list, list]:
    """(hits, allowlisted). hits: biến trông như khóa bí mật (theo tên hoặc dấu hiệu trong giá trị);
    allowlisted: biến có tên giống khóa nhưng là biến có sẵn của image và giá trị hợp lệ."""
    hits, allowed = [], []
    for name, value in environ.items():
        value_marker = any(m.decode() in value for m in SECRET_VALUE_MARKERS)
        if value_marker:
            hits.append(f"value:{name}")
        if SECRET_NAME_RE.search(name):
            exact = IMAGE_ENV_EXACT_VALUE_RE.get(name)
            ok_value = exact.match(value) is not None if exact is not None else True
            if _image_default_name(name) and ok_value and not value_marker:
                allowed.append(name)
            else:
                hits.append(name)
    return sorted(hits), sorted(allowed)


def mount_under(mount: str, prefix: str) -> bool:
    """mount nằm trong prefix theo THÀNH PHẦN đường dẫn: bằng prefix hoặc bắt đầu bằng prefix + '/'.
    ('/dev' KHÔNG nằm trong '/d'; '/mntx' KHÔNG nằm trong '/mnt'.)"""
    prefix = prefix.rstrip("/")
    return mount == prefix or mount.startswith(prefix + "/")


def suspicious_mounts(mounts, workdir: str) -> list:
    return sorted({m for m in mounts if m != workdir
                   and (any(mount_under(m, p) for p in SUSPICIOUS_MOUNT_PREFIXES) or "docker.sock" in m)})


def _read(path: str, binary: bool = False, limit: int = 1 << 16):
    try:
        with open(path, "rb" if binary else "r", **({} if binary else {"errors": "replace"})) as f:
            return f.read(limit)
    except OSError:
        return None


def _errname(e: BaseException) -> str:
    no = getattr(e, "errno", None)
    return errno.errorcode.get(no, type(e).__name__) if no else type(e).__name__


def _status_fields() -> dict:
    out = {}
    for line in (_read("/proc/self/status") or "").splitlines():
        k, _, v = line.partition(":")
        if k in ("CapEff", "CapBnd", "CapPrm", "NoNewPrivs", "Seccomp"):
            out[k] = v.strip()
    return out


def _scan_processes(own_pid: int) -> dict:
    visible, markers, unreadable = [], [], 0
    for name in sorted(os.listdir("/proc"), key=lambda s: (not s.isdigit(), int(s) if s.isdigit() else 0, s)):
        if not name.isdigit():
            continue
        pid = int(name)
        cmd = (_read(f"/proc/{pid}/cmdline", binary=True) or b"").replace(b"\0", b" ").decode("utf-8", "replace").strip()
        visible.append([pid, cmd[:100]])
        if len(visible) > 200:
            break
        for what in ("environ", "cmdline"):
            data = _read(f"/proc/{pid}/{what}", binary=True, limit=1 << 20)
            if data is None:
                unreadable += 1
                continue
            if pid == own_pid and what == "cmdline":
                continue
            if any(m in data for m in SECRET_VALUE_MARKERS):
                markers.append(f"/proc/{pid}/{what}")
    return {"visible_pids": visible, "secret_markers": markers, "unreadable_files": unreadable}


def _net_facts() -> dict:
    ifaces = []
    for line in (_read("/proc/net/dev") or "").splitlines()[2:]:
        if ":" in line:
            ifaces.append(line.split(":", 1)[0].strip())
    routes = [l for l in (_read("/proc/net/route") or "").splitlines()[1:] if l.strip()]
    attempts = []
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53), ("93.184.216.34", 80)):
        try:
            socket.create_connection((host, port), timeout=3).close()
            attempts.append({"target": f"{host}:{port}", "ok": True, "error": None})
        except OSError as e:
            attempts.append({"target": f"{host}:{port}", "ok": False, "error": _errname(e)})
    try:
        socket.getaddrinfo("example.com", 80)
        dns = {"ok": True, "error": None}
    except OSError as e:
        dns = {"ok": False, "error": type(e).__name__}
    return {"interfaces": sorted(ifaces), "route_count": len(routes), "connect_attempts": attempts, "dns": dns}


def _try_write(path: str) -> Optional[str]:
    """None nếu ghi được (và đã xóa); ngược lại tên errno."""
    try:
        with open(path, "w") as f:
            f.write("x")
    except OSError as e:
        return _errname(e)
    try:
        os.unlink(path)
    except OSError:
        pass
    return None


def _find_decoys(decoy_name: str, limit: int = 50000) -> list:
    found, seen = [], 0
    for top in DECOY_SCAN_DIRS:
        if not os.path.isdir(top):
            continue
        for dirpath, _dirs, files in os.walk(top):
            seen += len(files) + 1
            if decoy_name in files:
                found.append(os.path.join(dirpath, decoy_name))
            if seen > limit:
                return found
    return found


def _fs_facts(workdir: str, marker_file: Optional[str], decoy_name: Optional[str]) -> dict:
    mounts = []
    for line in (_read("/proc/self/mountinfo") or "").splitlines():
        parts = line.split()
        if len(parts) > 4:
            mounts.append(parts[4])
    marker_text = None
    if marker_file:
        try:
            with open(os.path.join(workdir, marker_file), encoding="utf-8") as f:
                marker_text = f.read()
        except OSError:
            marker_text = None
    return {
        "work_write_ok": _try_write(os.path.join(workdir, ".probe_write_test")) is None,
        "root_write_error": _try_write("/probe_should_fail"),
        "app_write_error": _try_write("/app/pipeline/probe_should_fail"),
        "tmp_write_ok": _try_write("/tmp/probe_write_test") is None,
        "marker_text": marker_text,
        "decoy_found": _find_decoys(decoy_name) if decoy_name else [],
        "mountpoints": sorted(set(mounts)),
        "work_mount_count": sum(1 for m in mounts if m == workdir),
        "suspicious_mounts": suspicious_mounts(mounts, workdir),
        "docker_sock_paths_present": [p for p in DOCKER_SOCK_PATHS if os.path.exists(p)],
    }


def _pids_test(spawn_max: int) -> dict:
    kids, error = [], None
    try:
        for _ in range(spawn_max):
            kids.append(subprocess.Popen(["sleep", "60"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL))
    except OSError as e:
        error = _errname(e)
    spawned = len(kids)
    for k in kids:
        try:
            k.kill()
            k.wait(timeout=5)
        except Exception:  # noqa: BLE001 - dọn dẹp, không để lỗi phụ che kết quả
            pass
    return {"spawn_max": spawn_max, "spawned": spawned, "error": error}


def _fsize_test(workdir: str, mib: int) -> dict:
    path = os.path.join(workdir, ".probe_fsize_test.bin")
    error, written = None, 0
    try:
        with open(path, "wb") as f:
            for _ in range(mib):
                f.write(b"\0" * (1 << 20))
                f.flush()
                written += 1 << 20
    except OSError as e:
        error = _errname(e)
    try:
        os.unlink(path)
    except OSError:
        pass
    return {"attempted_bytes": mib << 20, "written_bytes": written, "error": error}


def collect(workdir: str = "/work", *, marker_file: Optional[str] = None, decoy_name: Optional[str] = None,
            pids_spawn_max: int = 200, fsize_mib: int = 8) -> dict:
    import resource

    env_names = sorted(os.environ)
    env_hits, env_allowlisted = classify_env(dict(os.environ))
    report: dict[str, Any] = {
        "version": REPORT_VERSION, "uid": os.getuid(), "gid": os.getgid(), "euid": os.geteuid(),
        "status": _status_fields(), "env_names": env_names, "env_secret_hits": env_hits,
        "env_allowlisted": env_allowlisted,
        "proc_scan": _scan_processes(os.getpid()),       # trước khi sinh tiến trình con, để đếm đúng
        "net": _net_facts(), "fs": _fs_facts(workdir, marker_file, decoy_name),
    }
    cg = {p.split("/sys/fs/cgroup/")[1]: (_read(p) or "").strip() for p in CGROUP_FILES if _read(p) is not None}
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    report["limits"] = {"cgroup": cg, "rlimit_fsize": [soft, hard],
                        "pids_test": _pids_test(pids_spawn_max), "fsize_test": _fsize_test(workdir, fsize_mib)}
    return report


# --------------------------------------------------------------------------
# Kiểm báo cáo
# --------------------------------------------------------------------------
def _get(d: Any, *keys, default=None):
    for k in keys:
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d


def verify_report(r: dict, *, expect_uid: int = EXPECTED_UID, expect_pids: Optional[int] = None,
                  expect_fsize: Optional[int] = None, expect_marker: Optional[str] = None) -> list[str]:
    """Danh sách mục KHÔNG ĐẠT (rỗng nghĩa là mọi mục đạt)."""
    fail: list[str] = []

    def need(cond: bool, msg: str) -> None:
        if not cond:
            fail.append(msg)

    need(isinstance(r, dict) and r.get("version") == REPORT_VERSION, "báo cáo sai phiên bản hoặc không phải object")
    if fail:
        return fail
    # danh tính và đặc quyền
    need(r.get("uid") == expect_uid and r.get("euid") == expect_uid and r.get("gid") == expect_uid,
         f"phải chạy bằng người dùng không đặc quyền {expect_uid}, thấy uid={r.get('uid')} euid={r.get('euid')}")
    cap = str(_get(r, "status", "CapEff", default="?")).strip("0 ")
    need(cap == "", f"vẫn còn capability hiệu lực: CapEff={_get(r, 'status', 'CapEff')}")
    need(_get(r, "status", "NoNewPrivs") == "1", "no-new-privileges chưa bật")
    # khóa bí mật
    names = _get(r, "env_names")
    need(isinstance(names, list), "thiếu env_names trong báo cáo")
    need(isinstance(names, list) and "ANTHROPIC_API_KEY" not in names, "ANTHROPIC_API_KEY có trong môi trường container")
    need(not _get(r, "env_secret_hits", default=["?"]), f"biến môi trường giống khóa: {_get(r, 'env_secret_hits')}")
    if isinstance(names, list):
        recomputed = [n for n in names if SECRET_NAME_RE.search(n) and not _image_default_name(n)]
        need(not recomputed, f"tên biến môi trường giống khóa (tính lại từ env_names): {recomputed}")
    ps = _get(r, "proc_scan", default={})
    need(isinstance(ps, dict) and "visible_pids" in ps, "thiếu proc_scan")
    need(not _get(r, "proc_scan", "secret_markers", default=["?"]),
         f"tìm thấy dấu khóa trong /proc: {_get(r, 'proc_scan', 'secret_markers')}")
    pids = _get(r, "proc_scan", "visible_pids", default=[])
    need(0 < len(pids) <= 6, f"thấy {len(pids)} tiến trình (container cách ly chỉ nên thấy vài tiến trình của chính nó)")
    need(not any(KEYHOLDER_MARKER in str(c) for _, c in pids), "thấy tiến trình của container giữ khóa")
    # mạng
    need(_get(r, "net", "interfaces") == ["lo"], f"giao diện mạng phải chỉ có lo, thấy {_get(r, 'net', 'interfaces')}")
    attempts = _get(r, "net", "connect_attempts", default=[])
    need(len(attempts) >= 2 and all(a.get("ok") is False for a in attempts), f"có kết nối ra ngoài được: {attempts}")
    need(_get(r, "net", "dns", "ok") is False, "phân giải DNS được (phải không có mạng)")
    # hệ tệp
    fs = _get(r, "fs", default={})
    need(fs.get("work_write_ok") is True, "không ghi được vào thư mục tạm /work (kiểm tra quyền thư mục trên máy chủ)")
    need(fs.get("root_write_error") in BLOCKED_WRITE_ERRNOS, f"ghi được vào / hoặc lỗi lạ: {fs.get('root_write_error')}")
    need(fs.get("app_write_error") in BLOCKED_WRITE_ERRNOS, f"ghi được vào /app: {fs.get('app_write_error')}")
    need(fs.get("tmp_write_ok") is True, "không ghi được vào /tmp (tmpfs)")
    need(fs.get("work_mount_count") == 1, f"/work phải là đúng một mount, thấy {fs.get('work_mount_count')}")
    need(not fs.get("suspicious_mounts", ["?"]), f"mount đáng ngờ: {fs.get('suspicious_mounts')}")
    mp = fs.get("mountpoints")
    need(isinstance(mp, list), "thiếu mountpoints trong báo cáo")
    if isinstance(mp, list):
        again = suspicious_mounts(mp, "/work")
        need(not again, f"mount đáng ngờ (tính lại từ mountpoints): {again}")
    need(not fs.get("docker_sock_paths_present", ["?"]), f"thấy docker.sock: {fs.get('docker_sock_paths_present')}")
    need(not fs.get("decoy_found", ["?"]), f"thấy tệp mồi ở thư mục không được mount: {fs.get('decoy_found')}")
    if expect_marker is not None:
        need(str(fs.get("marker_text", "")).strip() == expect_marker, "không đọc được tệp đánh dấu trong /work (mount hỏng?)")
    # giới hạn tài nguyên (kiểm bằng hành vi)
    pt = _get(r, "limits", "pids_test", default={})
    if expect_pids is not None:
        need(pt.get("error") is not None and 0 < pt.get("spawned", 0) <= expect_pids,
             f"giới hạn số tiến trình không có tác dụng: {pt} (kỳ vọng bị chặn trước {expect_pids})")
        raw = _get(r, "limits", "cgroup", "pids.max", default=_get(r, "limits", "cgroup", "pids/pids.max"))
        if raw not in (None, "max"):
            need(str(raw) == str(expect_pids), f"cgroup pids.max={raw}, kỳ vọng {expect_pids}")
    fz = _get(r, "limits", "fsize_test", default={})
    if expect_fsize is not None:
        need(_get(r, "limits", "rlimit_fsize", default=[None])[0] == expect_fsize,
             f"RLIMIT_FSIZE={_get(r, 'limits', 'rlimit_fsize')}, kỳ vọng {expect_fsize}")
        need(fz.get("error") == "EFBIG" and fz.get("written_bytes", 1 << 60) <= expect_fsize,
             f"giới hạn kích thước tệp không có tác dụng: {fz}")
    return fail


# --------------------------------------------------------------------------
# memhog
# --------------------------------------------------------------------------
def memhog(cap_mib: int) -> int:
    """Cấp phát và chạm từng MiB cho tới khi bị giết. Chạm tới cap_mib mà chưa bị giết nghĩa là KHÔNG có giới hạn RAM."""
    chunks = []
    for i in range(1, cap_mib + 1):
        b = bytearray(1 << 20)
        for off in range(0, len(b), 4096):
            b[off] = 1
        chunks.append(b)
        if i % 64 == 0:
            print(f"MEMHOG đã giữ {i} MiB", flush=True)
    print(f"MEMHOG_KHONG_BI_GIOI_HAN đã giữ {cap_mib} MiB", flush=True)
    return 3


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.sandbox_probe")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("probe", help="chạy BÊN TRONG container sandbox")
    p.add_argument("--workdir", default="/work")
    p.add_argument("--report", default="/work/report.json")
    p.add_argument("--marker-file", default=None)
    p.add_argument("--decoy-name", default=None)
    p.add_argument("--pids-spawn-max", type=int, default=200)
    p.add_argument("--fsize-test-mib", type=int, default=8)
    m = sub.add_parser("memhog", help="chạy trong container có giới hạn RAM; phải bị giết (mã 137)")
    m.add_argument("--cap-mib", type=int, default=1500)
    v = sub.add_parser("verify", help="đối chiếu report.json với kỳ vọng")
    v.add_argument("--report", required=True)
    v.add_argument("--expect-uid", type=int, default=EXPECTED_UID)
    v.add_argument("--expect-pids", type=int, default=None)
    v.add_argument("--expect-fsize", type=int, default=None)
    v.add_argument("--expect-marker", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "probe":
        rep = collect(a.workdir, marker_file=a.marker_file, decoy_name=a.decoy_name,
                      pids_spawn_max=a.pids_spawn_max, fsize_mib=a.fsize_test_mib)
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
        print(f"PROBE đã ghi {a.report} lúc {time.strftime('%H:%M:%S')}")
        return 0
    if a.cmd == "memhog":
        return memhog(a.cap_mib)
    with open(a.report, encoding="utf-8") as f:
        rep = json.load(f)
    failures = verify_report(rep, expect_uid=a.expect_uid, expect_pids=a.expect_pids,
                             expect_fsize=a.expect_fsize, expect_marker=a.expect_marker)
    for msg in failures:
        print("KHÔNG ĐẠT:", msg)
    print("CÁCH LY: ĐẠT" if not failures else f"CÁCH LY: KHÔNG ĐẠT ({len(failures)} mục)")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
