"""Render một cảnh Manim ra mp4 (cần Manim). Phần điều phối nằm ở runner.py."""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from pipeline import config as cfg


@dataclass
class RenderResult:
    path: Path
    render_s: float
    scene: object = None  # scene đã render (để đọc drift / bounds_violations)


def render_scene(scene_factory, quality: str, media_dir: Path, name: str) -> RenderResult:
    """Render ở chất lượng `quality`; trả đường dẫn mp4, thời gian render và scene.

    `scene_factory` là callable không tham số trả về scene (lớp Scene hoặc functools.partial).
    Scene PHẢI được tạo bên trong tempconfig: camera và file writer của Manim đọc độ phân giải,
    fps, tên file ngay lúc khởi tạo. Tạo trước đó sẽ ra 1080p60 mặc định.
    """
    from manim import tempconfig

    q = cfg.QUALITY[quality]
    media_dir = Path(media_dir)
    media_dir.mkdir(parents=True, exist_ok=True)
    settings = {
        "pixel_width": q.width, "pixel_height": q.height, "frame_rate": q.fps,
        "media_dir": str(media_dir), "output_file": name,
        "disable_caching": True, "preview": False,
        "verbosity": "WARNING", "progress_bar": "none", "write_to_movie": True,
    }
    t0 = time.perf_counter()
    with tempconfig(settings):
        scene = scene_factory()
        scene.render()
        try:
            path = Path(scene.renderer.file_writer.movie_file_path)
        except AttributeError:
            path = None
    elapsed = time.perf_counter() - t0
    if path is None or not path.exists():
        found = sorted(media_dir.rglob(f"{name}.mp4"))
        if not found:
            raise FileNotFoundError(f"Không tìm thấy {name}.mp4 dưới {media_dir}")
        path = found[-1]
    return RenderResult(path, elapsed, scene)


def dry_run(scene_factory):
    """Chạy construct không ghi video để kiểm tra bố cục; trả về scene đã chạy.
    scene_factory nên tạo scene với skip_animations=True."""
    from manim import tempconfig

    with tempconfig({"write_to_movie": False, "disable_caching": True, "preview": False,
                     "verbosity": "WARNING", "progress_bar": "none"}):
        scene = scene_factory()
        scene.render()
    return scene
