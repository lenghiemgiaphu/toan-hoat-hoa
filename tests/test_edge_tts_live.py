"""Gọi edge-tts thật (cần mạng). Chạy: pytest -m network"""
import pytest

pytestmark = pytest.mark.network


def test_real_synthesis_vietnamese(tmp_path):
    pytest.importorskip("edge_tts")
    from pipeline.tts import EdgeTTSProvider

    out = tmp_path / "hello.mp3"
    dur = EdgeTTSProvider().synthesize("Học toán thật vui", out)
    assert out.exists() and 0.8 < dur < 6.0
