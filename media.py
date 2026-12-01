"""Tiện ích ffmpeg/ffprobe: đo độ dài, ghép tiếng vào cảnh, nối cảnh."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

from pipeline import config as cfg


class MediaError(RuntimeError):
    pass


def _run(cmd: list[str]) -> str:
    try:
        res = subprocess.run(cmd, check=True, capture_output=True, text=True)
    except FileNotFoundError as e:
        raise MediaError(f"Không tìm thấy lệnh {cmd[0]!r} trong PATH") from e
    except subprocess.CalledProcessError as e:
        tail = (e.stderr or "").strip().splitlines()[-8:]
        raise MediaError(f"{cmd[0]} lỗi (mã {e.returncode}): " + " | ".join(tail)) from e
    return res.stdout


def _ffmpeg(*args: str) -> None:
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", cfg.FFMPEG_LOGLEVEL, *args])


def probe_duration(path: str | Path) -> float:
    """Độ dài (giây) của file media, đọc từ container bằng ffprobe."""
    p = Path(path)
    if not p.exists():
        raise MediaError(f"File không tồn tại: {p}")
    out = _run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(p),
    ]).strip()
    try:
        return float(out)
    except ValueError as e:
        raise MediaError(f"ffprobe không trả về độ dài cho {p}: {out!r}") from e


def make_silence(duration_s: float, out_path: str | Path) -> Path:
    """Tạo file âm thanh im lặng (dùng khi chạy --no-tts). Đuôi file quyết định codec."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    _ffmpeg(
        "-f", "lavfi", "-i", f"anullsrc=r={cfg.AUDIO_SAMPLE_RATE}:cl=mono",
        "-t", f"{duration_s:.3f}", str(out),
    )
    return out


def mux_scene(video: str | Path, audio: str | Path, out: str | Path) -> Path:
    """Ghép audio vào video. Độ dài kết quả = độ dài video:
    audio ngắn hơn thì được đệm im lặng, dài hơn thì bị cắt.

    Cắt CHỦ ĐỘNG bằng `-t <độ dài video>` (ESC-G2-1 Q5). Chỉ dùng `-shortest` thì kết quả phụ thuộc
    phiên bản ffmpeg: trong image Docker (Lavf59 = ffmpeg 5.1) stream audio dài hơn video 0,04 s ở 480p
    và 0,15-0,19 s ở 720p; concat sau đó lấp khoảng hở bằng cách nhân đôi khung hình, nên file 720p
    dài hơn tổng các cảnh 0,84-0,89 s. `-shortest` vẫn giữ làm lưới an toàn."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    video_s = probe_duration(video)
    _ffmpeg(
        "-i", str(video), "-i", str(audio),
        "-filter_complex", "[1:a]apad[a]",
        "-map", "0:v:0", "-map", "[a]",
        "-c:v", "copy", "-c:a", cfg.AUDIO_CODEC, "-b:a", cfg.AUDIO_BITRATE,
        "-t", f"{video_s:.3f}", "-shortest", "-movflags", "+faststart", str(out),
    )
    return out


def concat_scenes(scenes: Sequence[str | Path], out: str | Path, *, reencode: bool = True) -> Path:
    """Nối các cảnh theo thứ tự bằng concat demuxer. Mặc định mã hoá lại để tránh lệch timestamp."""
    if not scenes:
        raise MediaError("Danh sách cảnh rỗng")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        lst = Path(td) / "list.txt"
        lines = []
        for s in scenes:
            ap = str(Path(s).resolve()).replace("'", "'\\''")
            lines.append(f"file '{ap}'")
        lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if reencode:
            codec = [
                "-c:v", "libx264", "-preset", cfg.VIDEO_PRESET, "-crf", str(cfg.VIDEO_CRF),
                "-pix_fmt", "yuv420p", "-c:a", cfg.AUDIO_CODEC, "-b:a", cfg.AUDIO_BITRATE,
            ]
        else:
            codec = ["-c", "copy"]
        _ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), *codec, "-movflags", "+faststart", str(out))
    return out


def extract_frame(video: str | Path, t_s: float, out_png: str | Path) -> Path:
    """Lấy một khung hình tại thời điểm t_s (bằng chứng hiển thị dấu tiếng Việt)."""
    out = Path(out_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    _ffmpeg("-ss", f"{t_s:.3f}", "-i", str(video), "-frames:v", "1", str(out))
    return out
