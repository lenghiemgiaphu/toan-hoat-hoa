"""Kiểm tra điều phối render bằng render_fn giả (không cần Manim)."""
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from pipeline import media
from pipeline.examples.scripts import ExampleSpec, SceneSpec
from pipeline.runner import run_example

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="cần ffmpeg")


@dataclass
class FakeResult:
    path: Path
    render_s: float
    scene: object = None


class FakeScene:
    def __init__(self, duration, extra=0.0):
        self.target_duration = duration
        self.extra = extra


def make_cls(extra=0.0):
    def cls(duration):
        return FakeScene(duration, extra)
    return cls


def fake_render(factory, quality, media_dir, name):
    scene = factory()  # giống render_scene thật: scene được tạo bên trong hàm render
    media_dir.mkdir(parents=True, exist_ok=True)
    out = media_dir / f"{name}.mp4"
    secs = scene.target_duration + scene.extra
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"testsrc=size=320x180:rate=15:duration={secs:.3f}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
    scene.drift = [("fake", 0.4)] if scene.extra else []
    scene.bounds_violations = []
    return FakeResult(out, 0.5, scene)


# 14 từ/cảnh -> ước lượng 14/3,0 = 4,7 giây/cảnh; dùng 12 cảnh để tổng nằm trong 45-60 giây
def spec_with(n_scenes, words):
    text = " ".join(["từ"] * words)
    return ExampleSpec("fake", "fake", "Giả", "hoaimy",
                       tuple(SceneSpec(f"S{i}", text) for i in range(n_scenes)))


def test_run_example_no_tts_end_to_end(tmp_path):
    spec = spec_with(12, 14)
    rep = run_example(spec, [make_cls()] * 12, qualities=["480p"], out_dir=tmp_path,
                      provider=None, render_fn=fake_render, log=lambda s: None)
    q = rep["qualities"]["480p"]
    assert rep["ok"] is True
    assert len(q["scenes"]) == 12 and all(s["sync_ok"] for s in q["scenes"])
    assert Path(q["final"]).exists() and Path(q["frame"]).exists()
    assert 45 <= q["total_s"] <= 60 and q["total_in_range"] is True
    saved = json.loads((tmp_path / "fake" / "report.json").read_text(encoding="utf-8"))
    assert saved["qualities"]["480p"]["total_render_s"] == pytest.approx(6.0)


def test_run_example_flags_sync_violation(tmp_path):
    spec = spec_with(12, 14)
    rep = run_example(spec, [make_cls(extra=0.8)] * 12, qualities=["480p"], out_dir=tmp_path,
                      provider=None, render_fn=fake_render, log=lambda s: None)
    assert rep["ok"] is False
    assert not any(s["sync_ok"] for s in rep["qualities"]["480p"]["scenes"])


def test_run_example_flags_total_out_of_range(tmp_path):
    spec = spec_with(2, 14)
    rep = run_example(spec, [make_cls()] * 2, qualities=["480p"], out_dir=tmp_path,
                      provider=None, render_fn=fake_render, log=lambda s: None)
    q = rep["qualities"]["480p"]
    assert q["total_in_range"] is False and rep["ok"] is False
    assert q["range_s"] == [45.0, 60.0] and "total_in_40_60s" not in q


def test_run_example_uses_provider_when_given(tmp_path):
    class FakeProvider:
        def __init__(self):
            self.calls = []

        def synthesize(self, text, out_path, voice=None):
            self.calls.append((text, voice))
            media.make_silence(4.0, out_path)  # 12 x 4,0 = 48 s, trong khoảng 45-60 s
            return media.probe_duration(out_path)

    prov = FakeProvider()
    spec = spec_with(12, 14)
    rep = run_example(spec, [make_cls()] * 12, qualities=["480p"], out_dir=tmp_path,
                      provider=prov, render_fn=fake_render, log=lambda s: None)
    assert len(prov.calls) == 12 and prov.calls[0][1] == "hoaimy"
    assert rep["tts"] == "edge-tts" and rep["ok"] is True


def test_report_includes_drift_and_bounds_info(tmp_path):
    spec = spec_with(12, 14)
    rep = run_example(spec, [make_cls(extra=0.8)] * 12, qualities=["480p"], out_dir=tmp_path,
                      provider=None, render_fn=fake_render, log=lambda s: None)
    sc = rep["qualities"]["480p"]["scenes"][0]
    assert sc["drift"] == [["fake", 0.4]] and sc["bounds_violations"] == 0


def test_scene_is_created_inside_render_fn_not_before(tmp_path):
    """Hồi quy lỗi 1080p60: runner phải đưa factory cho render_fn, không tạo scene sẵn."""
    seen = []

    def render(factory, quality, media_dir, name):
        seen.append(callable(factory) and not hasattr(factory, "target_duration"))
        return fake_render(factory, quality, media_dir, name)

    run_example(spec_with(12, 14), [make_cls()] * 12, qualities=["480p"], out_dir=tmp_path,
                provider=None, render_fn=render, log=lambda s: None)
    assert seen and all(seen)
