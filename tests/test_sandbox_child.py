"""Điểm vào trong container (sandbox_child) cho các đường KHÔNG cần Manim: job hỏng, kiểm tĩnh không đạt, mẫu lạ.
Đường render thật nằm ở test_sandbox_child_render.py (cần Manim, chạy trong nhóm 2)."""
import json

import pytest

from pipeline import errors
from pipeline import sandbox_child as sc
from pipeline import sandbox_io as sio

GOOD_HEAD = "from manim import *\nfrom scene_lib import *\n"


def job(**kw):
    return {"version": 1, "mode": "code", "quality": "480p", "duration": 6.0, "class_name": "Scene_1", **kw}


def run_child(tmp_path, j, source=None):
    sio.write_job(tmp_path, j, source)
    rc = sc.main([str(tmp_path)], install_alarm=False)
    return rc, sio.read_result(tmp_path)


def test_missing_job_json_exits_2_and_writes_result(tmp_path):
    rc = sc.main([str(tmp_path)], install_alarm=False)
    r = sio.read_result(tmp_path)
    assert rc == sc.EXIT_BAD_JOB and r["ok"] is False and r["error_class"] == errors.OTHER and "job" in r["error_text"]


def test_garbage_job_json_exits_2(tmp_path):
    (tmp_path / "job.json").write_text('{"mode": "shell"}', encoding="utf-8")
    assert sc.main([str(tmp_path)], install_alarm=False) == sc.EXIT_BAD_JOB
    assert sio.read_result(tmp_path)["ok"] is False


@pytest.mark.parametrize("source,rule", [
    (GOOD_HEAD + "import os\nclass Scene_1(VnScene):\n    def construct(self):\n        self.end_at()\n", "AST-01"),
    (GOOD_HEAD + "class Scene_1(VnScene):\n    def construct(self):\n        open('/etc/passwd')\n        self.end_at()\n", "AST-02"),
    (GOOD_HEAD + "class Scene_1(VnScene):\n    def construct(self):\n        MathTex(r'\\input{/etc/passwd}')\n        self.end_at()\n", "AST-09"),
    (GOOD_HEAD + "class Wrong(VnScene):\n    def construct(self):\n        self.end_at()\n", "AST-07"),
])
def test_static_violation_exits_2_without_executing_the_code(tmp_path, source, rule):
    rc, r = run_child(tmp_path, job(), source)
    assert rc == sc.EXIT_BAD_JOB and r["ok"] is False
    assert r["error_class"] == errors.AST_VIOLATION
    assert any(rule in v for v in r["violations"]) and rule in r["error_text"]


def test_syntax_error_is_classified_syntax_error(tmp_path):
    rc, r = run_child(tmp_path, job(), "class Scene_1(VnScene:\n  pass\n")
    assert rc == sc.EXIT_BAD_JOB and r["error_class"] == errors.SYNTAX_ERROR


def test_code_with_side_effect_never_runs_when_check_fails(tmp_path):
    marker = tmp_path / "pwned.txt"
    src = GOOD_HEAD + f"open({str(marker)!r}, 'w')\nclass Scene_1(VnScene):\n    def construct(self):\n        self.end_at()\n"
    rc, r = run_child(tmp_path, job(), src)
    assert rc == sc.EXIT_BAD_JOB and not marker.exists()


def test_unknown_template_exits_2(tmp_path):
    rc, r = run_child(tmp_path, {"version": 1, "mode": "template", "quality": "480p", "duration": 8.0,
                                 "template": "NoSuchTemplate", "params": {}})
    assert rc == sc.EXIT_BAD_JOB and "không có mẫu" in r["error_text"]


def test_template_params_with_tex_tokens_rejected_before_child_starts(tmp_path):
    with pytest.raises(sio.SandboxIOError, match="TeX"):
        sio.write_job(tmp_path, {"version": 1, "mode": "template", "quality": "480p", "duration": 8.0,
                                 "template": "GraphFunction", "params": {"expr": r"\input{x}"}})


def test_result_file_is_always_valid_json_with_all_fields(tmp_path):
    rc, r = run_child(tmp_path, job(), "class Scene_1(VnScene:\n")
    raw = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert raw["version"] == 1 and set(r) == {"ok", "error_class", "error_text", "render_s", "video_s", "target_duration",
                                              "timing_overflow", "drift", "bounds_violations", "violations",
                                              "wall_s", "peak_memory_bytes", "peak_pids", "workdir_bytes"}
    assert r["wall_s"] >= 0.0                                    # thất bại cũng được gắn thời gian tường


def test_exit_codes_are_distinct():
    assert (sc.EXIT_OK, sc.EXIT_RENDER_FAILED, sc.EXIT_BAD_JOB) == (0, 1, 2)


# ---------------------------------------------------------------- đo đỉnh tài nguyên từ cgroup (REPLY ESC-G2-3 mục c)
def _cg(tmp_path, files):
    for rel, content in files.items():
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(content, encoding="utf-8")
    return str(tmp_path)


def test_cgroup_v2_peaks_are_read(tmp_path):
    root = _cg(tmp_path, {"memory.peak": "123456789\n", "pids.peak": "37\n"})
    assert sc.read_cgroup_peaks(root) == {"peak_memory_bytes": 123456789, "peak_pids": 37}


def test_cgroup_v1_memory_peak_is_used_when_v2_file_is_missing(tmp_path):
    root = _cg(tmp_path, {"memory/memory.max_usage_in_bytes": "987654321\n"})
    assert sc.read_cgroup_peaks(root) == {"peak_memory_bytes": 987654321, "peak_pids": None}


def test_v2_wins_over_v1(tmp_path):
    root = _cg(tmp_path, {"memory.peak": "5\n", "memory/memory.max_usage_in_bytes": "9\n"})
    assert sc.read_cgroup_peaks(root)["peak_memory_bytes"] == 5


@pytest.mark.parametrize("content", ["max\n", "", "abc", "-5", "1.5", "12 34", "\x00\x01"])
def test_unreadable_or_garbage_peaks_are_none_not_guessed(tmp_path, content):
    root = _cg(tmp_path, {"memory.peak": content, "pids.peak": content})
    assert sc.read_cgroup_peaks(root) == {"peak_memory_bytes": None, "peak_pids": None}


def test_missing_cgroup_directory_gives_none(tmp_path):
    assert sc.read_cgroup_peaks(str(tmp_path / "khong_co")) == {"peak_memory_bytes": None, "peak_pids": None}


def test_stamp_adds_wall_time_and_peaks(tmp_path, monkeypatch):
    import time as _t

    monkeypatch.setattr(sc, "read_cgroup_peaks", lambda root="/sys/fs/cgroup": {"peak_memory_bytes": 7, "peak_pids": 3})
    r = sc._stamp(sc._empty_result(5.0), _t.perf_counter() - 2.0)
    assert r["peak_memory_bytes"] == 7 and r["peak_pids"] == 3 and r["wall_s"] >= 2.0 and r["workdir_bytes"] is None
    (tmp_path / "f.bin").write_bytes(b"x" * 10000)
    r = sc._stamp(sc._empty_result(5.0), _t.perf_counter(), tmp_path)
    assert r["workdir_bytes"] >= 10000
