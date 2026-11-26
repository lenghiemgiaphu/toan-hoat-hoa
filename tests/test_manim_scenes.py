"""Test cần Manim + LaTeX + font Be Vietnam Pro. Chạy trong Docker: pytest -m manim"""
import functools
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


def _fps(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=r_frame_rate", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    num, den = out.split("/")
    return float(num) / float(den)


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

    s = dry_run(lambda: S(duration=2.0, skip_animations=True))
    assert abs(s.elapsed - 2.0) < 0.1 and not s.drift


def test_overflow_is_detected():
    from manim import Square

    class S(VnScene):
        def construct(self):
            self.add(Square().move_to([20, 0, 0]))
            self.checkpoint(0.1)

    s = dry_run(lambda: S(duration=1.0, skip_animations=True))
    assert s.bounds_violations and s.bounds_violations[0].overflow > 5
    with pytest.raises(AssertionError):
        s.assert_in_frame()


@pytest.mark.parametrize("quality", ["480p", "720p"])
def test_smoke_scene_resolution_and_fps_match_config(quality, tmp_path):
    """Hồi quy: scene tạo ngoài tempconfig từng ra 1080p60 thay vì cấu hình."""
    q = cfg.QUALITY[quality]
    res = render_scene(functools.partial(SmokeScene, duration=4.0), quality, tmp_path / "m", "smoke")
    assert res.path.exists()
    assert _dims(res.path) == (q.width, q.height)
    assert _fps(res.path) == q.fps
    assert abs(media.probe_duration(res.path) - 4.0) <= cfg.SYNC_TOLERANCE_S


@pytest.mark.parametrize("cls", ALL_TEMPLATES, ids=lambda c: c.__name__)
def test_template_renders_480p_and_matches_target_duration(cls, tmp_path):
    res = render_scene(cls, "480p", tmp_path / "m", cls.__name__)
    scene = res.scene
    assert _dims(res.path) == (854, 480)
    assert _fps(res.path) == cfg.QUALITY["480p"].fps
    assert abs(media.probe_duration(res.path) - scene.target_duration) <= cfg.SYNC_TOLERANCE_S
    assert not scene.drift, f"hoạt hoạ dài hơn thời lượng mục tiêu: {scene.drift}"


@pytest.mark.parametrize("cls", ALL_TEMPLATES, ids=lambda c: c.__name__)
def test_template_stays_inside_safe_frame(cls):
    scene = dry_run(lambda: cls(skip_animations=True))
    scene.assert_in_frame()


@pytest.mark.parametrize("name,cls,narration", EXAMPLE_SCENES, ids=lambda x: x if isinstance(x, str) and len(x) < 30 else getattr(x, "__name__", "n"))
def test_example_scene_stays_inside_frame_and_fits_duration(name, cls, narration):
    dur = estimate_duration_s(narration)
    scene = dry_run(lambda: cls(duration=dur, skip_animations=True))
    scene.assert_in_frame()
    assert not scene.drift, scene.drift


def test_checkpoint_without_args_audits_but_does_not_wait():
    """ADR-014: checkpoint() chỉ kiểm tra bố cục, không chờ."""
    from manim import Square

    seen = {}

    class S(VnScene):
        def construct(self):
            self.add(Square().move_to([20, 0, 0]))
            seen["t0"] = self.elapsed
            self.checkpoint()
            seen["t1"] = self.elapsed

    s = dry_run(lambda: S(duration=5.0, skip_animations=True))
    assert seen["t1"] == seen["t0"] == 0.0
    assert s.bounds_violations and s.checkpoints == []  # đã audit, không ghi checkpoint chờ


def test_checkpoint_with_time_still_waits_and_label_is_optional():
    class S(VnScene):
        def construct(self):
            self.checkpoint(1.0)
            self.checkpoint(2.0, "hai")

    s = dry_run(lambda: S(duration=3.0, skip_animations=True))
    assert abs(s.elapsed - 2.0) < 0.1
    assert [lbl for lbl, _ in s.checkpoints] == ["1.00s", "hai"]


ALL_SCENE_CLASSES = list(ALL_TEMPLATES) + [c for _, c, _ in EXAMPLE_SCENES] + [SmokeScene]


@pytest.mark.parametrize("cls", ALL_SCENE_CLASSES, ids=lambda c: c.__name__)
def test_every_scene_can_be_created_with_duration_only(cls):
    """Mọi cảnh tạo được bằng cls(duration=T) (ADR-014)."""
    scene = cls(duration=7.5)
    assert scene.target_duration == 7.5
