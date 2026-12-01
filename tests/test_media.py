import shutil
import subprocess

import pytest

from pipeline import media

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
                                reason="cần ffmpeg/ffprobe")


def _video(path, seconds, fps=15, size="320x180"):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"testsrc=size={size}:rate={fps}:duration={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def _tone(path, seconds):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"sine=frequency=440:duration={seconds}", str(path)], check=True)
    return path


def _has_audio(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                          "stream=codec_name", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    return bool(out)


def _stream_duration(path, sel):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", sel, "-show_entries",
                          "stream=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    return float(out)


# Một khung AAC ở 24 kHz dài 1024/24000 = 0,0427 s; cho phép tối đa một khung lệch.
AAC_FRAME_S = 1024 / 24000


@pytest.mark.parametrize("audio_s", [1.0, 5.0])
@pytest.mark.parametrize("fps", [15, 30])
def test_mux_audio_stream_not_longer_than_video_stream(tmp_path, audio_s, fps):
    """ESC-G2-1 Q5: stream audio không được dài hơn stream video quá một khung AAC,
    dù audio ngắn hay dài hơn video, ở cả 480p15 và 720p30. Test này cần chạy lại trong Docker
    (ffmpeg 5.1) vì chỗ lệch 0,15-0,19 s chỉ thấy ở bản đó."""
    v = _video(tmp_path / "v.mp4", 3, fps=fps)
    a = _tone(tmp_path / "a.wav", audio_s)
    out = media.mux_scene(v, a, tmp_path / "o.mp4")
    va, au = _stream_duration(out, "v:0"), _stream_duration(out, "a:0")
    assert au <= va + AAC_FRAME_S + 0.005, (va, au)


def test_probe_duration(tmp_path):
    v = _video(tmp_path / "v.mp4", 2)
    assert media.probe_duration(v) == pytest.approx(2.0, abs=0.15)


def test_probe_missing_file_raises(tmp_path):
    with pytest.raises(media.MediaError):
        media.probe_duration(tmp_path / "nope.mp4")


def test_make_silence(tmp_path):
    a = media.make_silence(1.5, tmp_path / "s.wav")
    assert media.probe_duration(a) == pytest.approx(1.5, abs=0.1)


def test_mux_pads_short_audio_to_video_length(tmp_path):
    v = _video(tmp_path / "v.mp4", 3)
    a = _tone(tmp_path / "a.wav", 1)
    out = media.mux_scene(v, a, tmp_path / "o.mp4")
    assert media.probe_duration(out) == pytest.approx(3.0, abs=0.2)
    assert _has_audio(out)


def test_mux_truncates_long_audio_to_video_length(tmp_path):
    v = _video(tmp_path / "v.mp4", 2)
    a = _tone(tmp_path / "a.wav", 5)
    out = media.mux_scene(v, a, tmp_path / "o.mp4")
    assert media.probe_duration(out) == pytest.approx(2.0, abs=0.2)


def test_concat_scenes_sums_durations(tmp_path):
    parts = []
    for i, secs in enumerate((1, 2, 1.5)):
        v = _video(tmp_path / f"v{i}.mp4", secs)
        a = _tone(tmp_path / f"a{i}.wav", secs)
        parts.append(media.mux_scene(v, a, tmp_path / f"av{i}.mp4"))
    out = media.concat_scenes(parts, tmp_path / "final.mp4")
    assert media.probe_duration(out) == pytest.approx(4.5, abs=0.3)
    assert _has_audio(out)


def test_concat_total_close_to_sum_of_scene_videos(tmp_path):
    """File cuối không được dài hơn tổng độ dài video các cảnh quá 0,1 s (trước sửa Q5: +0,84-0,89 s ở 720p)."""
    parts, video_sum = [], 0.0
    for i, secs in enumerate((2.2, 2.7, 2.4)):
        v = _video(tmp_path / f"v{i}.mp4", secs, fps=30)
        video_sum += media.probe_duration(v)
        a = _tone(tmp_path / f"a{i}.wav", secs + 0.03)
        parts.append(media.mux_scene(v, a, tmp_path / f"av{i}.mp4"))
    out = media.concat_scenes(parts, tmp_path / "final.mp4")
    assert media.probe_duration(out) <= video_sum + 0.1


def test_concat_handles_quote_in_path(tmp_path):
    d = tmp_path / "it's here"
    d.mkdir()
    v = _video(d / "v.mp4", 1)
    a = _tone(d / "a.wav", 1)
    av = media.mux_scene(v, a, d / "av.mp4")
    out = media.concat_scenes([av], tmp_path / "f.mp4")
    assert media.probe_duration(out) == pytest.approx(1.0, abs=0.2)


def test_concat_empty_list_raises(tmp_path):
    with pytest.raises(media.MediaError):
        media.concat_scenes([], tmp_path / "x.mp4")


def test_extract_frame(tmp_path):
    v = _video(tmp_path / "v.mp4", 2)
    png = media.extract_frame(v, 1.0, tmp_path / "f.png")
    assert png.exists() and png.stat().st_size > 100
