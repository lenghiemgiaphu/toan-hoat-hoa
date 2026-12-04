"""Hợp đồng job/result và bộ đọc tệp an toàn (ADR-030). Thuần Python, không cần Manim.
Tệp trong thư mục tạm là dữ liệu KHÔNG ĐÁNG TIN (mã LLM chạy trong container có thể ghi bất cứ gì)."""
import json
import os

import pytest

from pipeline import config as cfg
from pipeline import sandbox_io as sio

GOOD_CODE_JOB = {"version": 1, "mode": "code", "quality": "480p", "duration": 8.0, "class_name": "Scene_1"}
GOOD_TPL_JOB = {"version": 1, "mode": "template", "quality": "720p", "duration": 10, "template": "GraphFunction",
                "params": {"expr": "x^2", "x_range": [-3, 3]}}
GOOD_RESULT = {"ok": True, "error_class": None, "error_text": None, "render_s": 3.2, "video_s": 8.01,
               "target_duration": 8.0, "timing_overflow": False, "drift": [], "bounds_violations": [], "violations": []}


# ---------------------------------------------------------------- job
def test_valid_jobs_are_normalized():
    j = sio.validate_job(GOOD_CODE_JOB)
    assert j == {"version": 1, "mode": "code", "quality": "480p", "duration": 8.0, "class_name": "Scene_1"}
    t = sio.validate_job(GOOD_TPL_JOB)
    assert t["template"] == "GraphFunction" and t["params"]["expr"] == "x^2" and t["duration"] == 10.0
    assert sio.validate_job({"version": 1, "mode": "smoke", "quality": "480p", "duration": 4})["mode"] == "smoke"


@pytest.mark.parametrize("patch,fragment", [
    ({"version": 2}, "version"),
    ({"mode": "shell"}, "mode"),
    ({"quality": "4k"}, "quality"),
    ({"duration": 0.5}, "duration"),
    ({"duration": 999}, "duration"),
    ({"duration": True}, "duration"),
    ({"duration": float("nan")}, "duration"),
    ({"duration": "8"}, "duration"),
    ({"class_name": "Scene_9"}, "class_name"),
    ({"class_name": "Scene_1; rm -rf /"}, "class_name"),
    ({"class_name": "Scene_1\n"}, "class_name"),                  # "$" của regex khớp cả trước dấu xuống dòng cuối
    ({"class_name": None}, "class_name"),
    ({"extra": 1}, "khóa lạ"),
])
def test_job_rejects(patch, fragment):
    with pytest.raises(sio.SandboxIOError) as ei:
        sio.validate_job({**GOOD_CODE_JOB, **patch})
    assert fragment in str(ei.value)


@pytest.mark.parametrize("patch,fragment", [
    ({"template": "../etc/passwd"}, "template"),
    ({"template": "GraphFunction\n"}, "template"),
    ({"params": {"expr\n": 1}}, "tên tham số"),
    ({"template": ""}, "template"),
    ({"template": 5}, "template"),
    ({"params": []}, "params"),
    ({"params": {"duration": 1}}, "tên tham số"),            # không cho params đè duration
    ({"params": {"skip_animations": True}}, "tên tham số"),
    ({"params": {"Bad Key": 1}}, "tên tham số"),
    ({"params": {"expr": r"\input{/etc/passwd}"}}, "TeX"),    # ADR-026: lọc token TeX của mọi chuỗi trong params
    ({"params": {"a": ["x", {"b": r"\openin1=x"}]}}, "TeX"),
])
def test_template_job_rejects(patch, fragment):
    with pytest.raises(sio.SandboxIOError) as ei:
        sio.validate_job({**GOOD_TPL_JOB, **patch})
    assert fragment in str(ei.value)


def test_job_must_be_object():
    for bad in (None, [], "x", 3):
        with pytest.raises(sio.SandboxIOError):
            sio.validate_job(bad)


def test_write_and_read_job_roundtrip(tmp_path):
    sio.write_job(tmp_path, GOOD_CODE_JOB, "x = 1\n")
    assert (tmp_path / "scene.py").read_text(encoding="utf-8") == "x = 1\n"
    assert sio.read_job(tmp_path) == sio.validate_job(GOOD_CODE_JOB)
    sio.write_job(tmp_path, GOOD_TPL_JOB)
    assert sio.read_job(tmp_path)["params"] == {"expr": "x^2", "x_range": [-3, 3]}


def test_write_job_code_needs_source_and_limits(tmp_path):
    with pytest.raises(sio.SandboxIOError, match="mã nguồn"):
        sio.write_job(tmp_path, GOOD_CODE_JOB)
    with pytest.raises(sio.SandboxIOError, match="quá lớn"):
        sio.write_job(tmp_path, GOOD_CODE_JOB, "x" * (cfg.SANDBOX_MAX_CODE_BYTES * 4 + 1))


def test_read_job_rejects_garbage(tmp_path):
    (tmp_path / "job.json").write_text("{không phải json", encoding="utf-8")
    with pytest.raises(sio.SandboxIOError, match="JSON"):
        sio.read_job(tmp_path)
    (tmp_path / "job.json").write_text("[]", encoding="utf-8")
    with pytest.raises(sio.SandboxIOError):
        sio.read_job(tmp_path)
    (tmp_path / "job.json").write_text(" " * (sio.MAX_JOB_BYTES + 1), encoding="utf-8")
    with pytest.raises(sio.UnsafeFileError, match="quá lớn"):
        sio.read_job(tmp_path)


# ---------------------------------------------------------------- đọc tệp an toàn
def test_read_bytes_safe_ok_and_missing(tmp_path):
    (tmp_path / "a.bin").write_bytes(b"abc")
    assert sio.read_bytes_safe(tmp_path, "a.bin", 10) == b"abc"
    with pytest.raises(FileNotFoundError):
        sio.read_bytes_safe(tmp_path, "khong_co.bin", 10)


def test_read_rejects_oversize(tmp_path):
    (tmp_path / "big.bin").write_bytes(b"x" * 11)
    with pytest.raises(sio.UnsafeFileError, match="quá lớn"):
        sio.read_bytes_safe(tmp_path, "big.bin", 10)


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="cần symlink")
def test_symlink_file_is_refused_even_if_target_is_harmless(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("bí mật của máy chủ", encoding="utf-8")
    wd = tmp_path / "wd"
    wd.mkdir()
    os.symlink(str(outside), str(wd / "result.json"))            # đường dẫn tuyệt đối TRÊN MÁY CHỦ
    with pytest.raises(sio.UnsafeFileError, match="symlink"):
        sio.read_text_safe(wd, "result.json", 1000)
    with pytest.raises(sio.UnsafeFileError, match="symlink"):
        sio.read_result(wd)


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="cần symlink")
def test_symlink_directory_component_is_refused(tmp_path):
    secret_dir = tmp_path / "secret"
    secret_dir.mkdir()
    (secret_dir / "scene.mp4").write_bytes(b"VIDEO-CUA-NGUOI-KHAC")
    wd = tmp_path / "wd"
    wd.mkdir()
    os.symlink(str(secret_dir), str(wd / "output"))               # output/ là symlink ra ngoài
    with pytest.raises(sio.UnsafeFileError, match="symlink"):
        sio.copy_file_safe(wd, sio.VIDEO_REL, tmp_path / "copy.mp4", 1000)
    assert not (tmp_path / "copy.mp4").exists()


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="cần mkfifo")
def test_fifo_is_refused_without_blocking(tmp_path):
    os.mkfifo(str(tmp_path / "result.json"))
    with pytest.raises(sio.UnsafeFileError, match="không phải tệp thường"):
        sio.read_text_safe(tmp_path, "result.json", 1000)


def test_directory_is_refused(tmp_path):
    (tmp_path / "result.json").mkdir()
    with pytest.raises(sio.UnsafeFileError, match="không phải tệp thường"):
        sio.read_text_safe(tmp_path, "result.json", 1000)


@pytest.mark.parametrize("rel", ["../x", "a/../../x", "/etc/passwd", "", "."])
def test_relative_path_traversal_refused(tmp_path, rel):
    with pytest.raises((sio.UnsafeFileError, FileNotFoundError, IsADirectoryError)):
        sio.read_bytes_safe(tmp_path, rel, 100)


def test_copy_file_safe_copies_and_limits(tmp_path):
    wd = tmp_path / "wd"
    (wd / "output").mkdir(parents=True)
    (wd / "output" / "scene.mp4").write_bytes(b"0123456789")
    assert sio.copy_file_safe(wd, sio.VIDEO_REL, tmp_path / "out" / "v.mp4", 100) == 10
    assert (tmp_path / "out" / "v.mp4").read_bytes() == b"0123456789"
    with pytest.raises(sio.UnsafeFileError):
        sio.copy_file_safe(wd, sio.VIDEO_REL, tmp_path / "out2.mp4", 5)
    assert not (tmp_path / "out2.mp4").exists()


# ---------------------------------------------------------------- result
def test_result_roundtrip(tmp_path):
    sio.write_result(tmp_path, GOOD_RESULT)
    assert not (tmp_path / "result.json.tmp").exists()
    r = sio.read_result(tmp_path)
    assert r["ok"] is True and r["video_s"] == 8.01 and r["drift"] == [] and r["error_class"] is None


def test_read_result_missing_is_none(tmp_path):
    assert sio.read_result(tmp_path) is None


def _res(**patch):
    return {**GOOD_RESULT, **patch}


@pytest.mark.parametrize("patch", [
    {"ok": "yes"},
    {"ok": 1},
    {"error_class": "NOT_A_CLASS"},
    {"render_s": "3"},
    {"render_s": float("inf")},
    {"video_s": True},
    {"target_duration": None},
    {"timing_overflow": "no"},
    {"drift": "abc"},
    {"drift": [["a"]]},
    {"drift": [[1, 2]]},
    {"drift": [["a", "b"]]},
    {"bounds_violations": [{"t": 1}]},
    {"bounds_violations": ["x"]},
    {"bounds_violations": {"a": 1}},
    {"violations": 5},
])
def test_forged_or_malformed_result_is_rejected(patch):
    with pytest.raises(sio.SandboxIOError):
        sio.normalize_result(_res(**patch))


def test_result_not_object_or_bad_json(tmp_path):
    with pytest.raises(sio.SandboxIOError):
        sio.normalize_result([1, 2])
    (tmp_path / "result.json").write_text("{" * 100000, encoding="utf-8")        # lồng sâu
    with pytest.raises(sio.SandboxIOError, match="JSON"):
        sio.read_result(tmp_path)
    (tmp_path / "result.json").write_text("x" * (cfg.SANDBOX_MAX_RESULT_BYTES + 1), encoding="utf-8")
    with pytest.raises(sio.UnsafeFileError, match="quá lớn"):
        sio.read_result(tmp_path)


def test_result_truncates_long_text_and_lists():
    r = sio.normalize_result(_res(error_text="x" * 100000, violations=["v"] * 1000,
                                  drift=[["l", 0.5]] * 1000, bounds_violations=[{"t": 1, "kind": "k", "overflow": 2}] * 1000))
    assert len(r["error_text"]) <= sio.MAX_ERROR_TEXT + 20
    assert len(r["violations"]) == len(r["drift"]) == len(r["bounds_violations"]) == sio.MAX_LIST_ITEMS


def test_result_drops_unknown_keys():
    r = sio.normalize_result(_res(evil="rm -rf /", version=1))
    assert "evil" not in r and "version" not in r


# ---------------------------------------------------------------- trường đo tài nguyên (REPLY ESC-G2-3 mục c)
def test_result_peak_fields_roundtrip_and_defaults(tmp_path):
    r = sio.normalize_result(_res())                                   # GOOD_RESULT không có trường mới
    assert r["wall_s"] == 0.0 and r["peak_memory_bytes"] is None and r["peak_pids"] is None
    r = sio.normalize_result(_res(wall_s=12.5, peak_memory_bytes=734003200, peak_pids=41))
    assert (r["wall_s"], r["peak_memory_bytes"], r["peak_pids"]) == (12.5, 734003200, 41)
    sio.write_result(tmp_path, _res(wall_s=3.0, peak_memory_bytes=1, peak_pids=2))
    assert sio.read_result(tmp_path)["peak_memory_bytes"] == 1


@pytest.mark.parametrize("patch", [
    {"peak_memory_bytes": "5"}, {"peak_memory_bytes": -1}, {"peak_memory_bytes": True}, {"peak_memory_bytes": 1.5},
    {"peak_memory_bytes": 1 << 60}, {"peak_pids": "3"}, {"peak_pids": -2}, {"peak_pids": False},
    {"wall_s": "x"}, {"wall_s": float("inf")}, {"wall_s": None},
])
def test_forged_peak_fields_are_rejected(patch):
    with pytest.raises(sio.SandboxIOError):
        sio.normalize_result(_res(**patch))


# ---------------------------------------------------------------- đo dung lượng thư mục tạm (số liệu cho ESC-G2-4)
def test_workdir_bytes_field_roundtrip_and_forgery():
    assert sio.normalize_result(_res())["workdir_bytes"] is None
    assert sio.normalize_result(_res(workdir_bytes=123456))["workdir_bytes"] == 123456
    for bad in ("5", -1, True, 1.5, 1 << 60):
        with pytest.raises(sio.SandboxIOError):
            sio.normalize_result(_res(workdir_bytes=bad))


def test_dir_usage_counts_nested_files(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    (tmp_path / "a" / "x.bin").write_bytes(b"x" * 50000)
    (tmp_path / "a" / "b" / "y.bin").write_bytes(b"y" * 70000)
    used = sio.dir_usage_bytes(tmp_path)
    assert 120000 <= used < 120000 + 6 * 4096


def test_dir_usage_empty_missing_and_entry_cap(tmp_path):
    assert sio.dir_usage_bytes(tmp_path) >= 0
    assert sio.dir_usage_bytes(tmp_path / "khong_co") is None
    for i in range(30):
        (tmp_path / f"f{i}").write_bytes(b"1")
    assert sio.dir_usage_bytes(tmp_path, max_entries=10) is None          # quá nhiều mục: không duyệt vô hạn
    assert sio.dir_usage_bytes(tmp_path, max_entries=1000) > 0


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="cần symlink")
def test_dir_usage_does_not_follow_symlinks(tmp_path):
    big = tmp_path / "outside"
    big.mkdir()
    (big / "huge.bin").write_bytes(b"z" * 1_000_000)
    wd = tmp_path / "wd"
    wd.mkdir()
    os.symlink(str(big), str(wd / "link_to_dir"))
    os.symlink(str(big / "huge.bin"), str(wd / "link_to_file"))
    assert sio.dir_usage_bytes(wd) < 100000                               # chỉ tính chính các symlink, không tính đích
