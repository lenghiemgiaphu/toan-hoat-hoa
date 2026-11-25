"""Test cần Manim + LaTeX + font Be Vietnam Pro. Chạy trong Docker: pytest -m manim"""
import subprocess

import pytest

pytestmark = pytest.mark.manim
pytest.importorskip("manim")

from pipeline import config as cfg  # noqa: E402
from pipeline import examples  # noqa: E402
from pipeline.render import dry_run, render_scene  # noqa: E402
from pipeline.scene_lib.base import VnScene  # noqa: E402
from pipeline.scene_lib.templates import ALL_TEMPLATES  # noqa: E402
from pipeline.smoke import SmokeScene  # noqa: E402
from pipeline.tts import estimate_duration_s  # noqa: E402
from pipeline import media  # noqa: E402

EXAMPLE_SCENES = [
    (name, cls, spec_scene.narration)
    for name in examples.names()
    for cls, spec_scene in zip(examples.load_scene_classes(name), examples.get_spec(name).scenes)
]


def _dims(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    w, h = out.split(",")
    return int(w), int(h)


def test_vn_uses_configured_font_and_shrinks_long_text():
    s = VnScene()
    t = s.vn("Học toán thật vui")
    assert t.font == cfg.FONT_VN
    long = s.vn("Rất dài " * 80)
    assert long.width <= 2 * cfg.SAFE_X + 1e-6


def test_checkpoint_waits_until_target_time():
    class S(VnScene):
        def construct(self):
            self.checkpoint(1.0)
            self.end_at()

    s = S(duration=2.0, skip_animations=True)
    dry_run(s)
    assert abs(s.elapsed - 2.0) < 0.1 and not s.drift


def test_overflow_is_detected():
    from manim import Square

    class S(VnScene):
        def construct(self):
            self.add(Square().move_to([20, 0, 0]))
            self.checkpoint(0.1)

    s = S(duration=1.0, skip_animations=True)
    dry_run(s)
    assert s.bounds_violations and s.bounds_violations[0].overflow > 5
    with pytest.raises(AssertionError):
        s.assert_in_frame()


def test_smoke_scene_renders_480p_with_vietnamese_and_mathtex(tmp_path):
    res = render_scene(SmokeScene(duration=4.0), "480p", tmp_path / "m", "smoke")
    assert res.path.exists()
    assert _dims(res.path) == (854, 480)
    assert abs(media.probe_duration(res.path) - 4.0) <= cfg.SYNC_TOLERANCE_S


@pytest.mark.parametrize("cls", ALL_TEMPLATES, ids=lambda c: c.__name__)
def test_template_renders_480p_and_matches_target_duration(cls, tmp_path):
    scene = cls()
    res = render_scene(scene, "480p", tmp_path / "m", cls.__name__)
    assert _dims(res.path) == (854, 480)
    assert abs(media.probe_duration(res.path) - scene.target_duration) <= cfg.SYNC_TOLERANCE_S
    assert not scene.drift, f"hoạt hoạ dài hơn thời lượng mục tiêu: {scene.drift}"


@pytest.mark.parametrize("cls", ALL_TEMPLATES, ids=lambda c: c.__name__)
def test_template_stays_inside_safe_frame(cls):
    scene = cls(skip_animations=True)
    dry_run(scene)
    scene.assert_in_frame()


@pytest.mark.parametrize("name,cls,narration", EXAMPLE_SCENES, ids=lambda x: x if isinstance(x, str) and len(x) < 30 else getattr(x, "__name__", "n"))
def test_example_scene_stays_inside_frame_and_fits_duration(name, cls, narration):
    scene = cls(duration=estimate_duration_s(narration), skip_animations=True)
    dry_run(scene)
    scene.assert_in_frame()
    assert not scene.drift, scene.drift
