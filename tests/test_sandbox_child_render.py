"""Render thật bên trong sandbox_child (cần Manim + LaTeX + font). Chạy trong nhóm 2 (Docker).
Gọi main() trong CÙNG tiến trình test (install_alarm=False); cách ly container được kiểm riêng bằng check_isolation.ps1."""
import pytest

pytestmark = pytest.mark.manim
pytest.importorskip("manim")

from pipeline import config as cfg  # noqa: E402
from pipeline import errors  # noqa: E402
from pipeline import media  # noqa: E402
from pipeline import sandbox_child as sc  # noqa: E402
from pipeline import sandbox_io as sio  # noqa: E402
from pipeline import sandbox_run as sr  # noqa: E402


def run_child(tmp_path, kind):
    sr.prepare_demo(tmp_path, kind)
    rc = sc.main([str(tmp_path)], install_alarm=False)
    return rc, sio.read_result(tmp_path)


@pytest.mark.parametrize("kind", ["smoke", "code", "template"])
def test_child_renders_each_mode(kind, tmp_path):
    rc, r = run_child(tmp_path, kind)
    assert rc == sc.EXIT_OK and r["ok"] is True, r
    video = tmp_path / "output" / "scene.mp4"
    assert video.is_file() and video.stat().st_size > 1000
    assert r["video_s"] == pytest.approx(media.probe_duration(video), abs=0.01)
    assert abs(r["video_s"] - r["target_duration"]) <= cfg.SYNC_TOLERANCE_S
    assert r["timing_overflow"] is False and r["drift"] == []
    # số đo tài nguyên (REPLY ESC-G2-3 mục c): thời gian tường và dung lượng luôn có; đỉnh RAM/pids là số hoặc None (không đoán)
    assert r["wall_s"] >= r["render_s"] > 0 and r["workdir_bytes"] > 0
    assert r["peak_memory_bytes"] is None or r["peak_memory_bytes"] > 0
    assert r["peak_pids"] is None or r["peak_pids"] > 0
    ok, lines = sr.inspect_result(tmp_path)
    assert ok, lines


def test_code_mode_resolves_scene_lib_alias_and_star_import():
    import sys

    import pipeline.scene_lib  # noqa: F401

    sc._install_scene_lib_alias()
    ns = {}
    exec("from scene_lib import *", ns)
    assert ns["VnScene"].__name__ == "VnScene" and sys.modules["scene_lib"] is pipeline.scene_lib


def test_runtime_api_error_is_reported_and_classified(tmp_path):
    src = ("from manim import *\nfrom scene_lib import *\n\n\nclass Scene_1(VnScene):\n    def construct(self):\n"
           "        self.add(Circle(colour=RED))\n        self.end_at()\n")
    sio.write_job(tmp_path, {"version": 1, "mode": "code", "quality": "480p", "duration": 4.0, "class_name": "Scene_1"}, src)
    rc = sc.main([str(tmp_path)], install_alarm=False)
    r = sio.read_result(tmp_path)
    assert rc == sc.EXIT_RENDER_FAILED and r["ok"] is False
    assert r["error_class"] == errors.API_HALLUCINATION and "colour" in r["error_text"]
    assert not (tmp_path / "output" / "scene.mp4").exists()


def test_template_with_unknown_param_is_api_hallucination(tmp_path):
    sio.write_job(tmp_path, {"version": 1, "mode": "template", "quality": "480p", "duration": 8.0,
                             "template": "GraphFunction", "params": {"func": "x"}})
    rc = sc.main([str(tmp_path)], install_alarm=False)
    assert rc == sc.EXIT_RENDER_FAILED and sio.read_result(tmp_path)["error_class"] == errors.API_HALLUCINATION


def test_template_with_bad_expr_fails_cleanly(tmp_path):
    sio.write_job(tmp_path, {"version": 1, "mode": "template", "quality": "480p", "duration": 8.0,
                             "template": "GraphFunction", "params": {"expr": "2x"}})
    rc = sc.main([str(tmp_path)], install_alarm=False)
    r = sio.read_result(tmp_path)
    assert rc == sc.EXIT_RENDER_FAILED and r["ok"] is False and "dấu *" in r["error_text"]
