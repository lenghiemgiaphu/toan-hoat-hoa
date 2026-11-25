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


class FakeScene:
    def __init__(self, duration, extra=0.0):
        self.target_duration = duration
        self.extra = extra


def make_cls(extra=0.0):
    def cls(duration):
        return FakeScene(duration, extra)
    return cls


def fake_render(scene, quality, media_dir, name):
    media_dir.mkdir(parents=True, exist_ok=True)
    out = media_dir / f"{name}.mp4"
    secs = scene.target_duration + scene.extra
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"testsrc=size=320x180:rate=15:duration={secs:.3f}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
    return FakeResult(out, 0.5)


# ~12 từ/cảnh -> ước lượng khoảng 3,3 giây/cảnh; dùng 12 cảnh để tổng nằm trong 40-60 giây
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
    assert 40 <= q["total_s"] <= 60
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
    assert rep["qualities"]["480p"]["total_in_40_60s"] is False and rep["ok"] is False


def test_run_example_uses_provider_when_given(tmp_path):
    class FakeProvider:
        def __init__(self):
            self.calls = []

        def synthesize(self, text, out_path, voice=None):
            self.calls.append((text, voice))
            media.make_silence(3.5, out_path)
            return media.probe_duration(out_path)

    prov = FakeProvider()
    spec = spec_with(12, 14)
    rep = run_example(spec, [make_cls()] * 12, qualities=["480p"], out_dir=tmp_path,
                      provider=prov, render_fn=fake_render, log=lambda s: None)
    assert len(prov.calls) == 12 and prov.calls[0][1] == "hoaimy"
    assert rep["tts"] == "edge-tts" and rep["ok"] is True
