import asyncio

import pytest

from pipeline import config as cfg
from pipeline.tts import (EdgeTTSProvider, TTSError, TTSProvider, estimate_duration_s,
                          max_words_for, resolve_voice, voice_key, words_per_sec)


class FakeComm:
    def __init__(self, behaviour):
        self.behaviour = behaviour

    async def save(self, path):
        await self.behaviour(path)


def make_provider(behaviours, **kw):
    calls = {"n": 0, "voices": [], "sleeps": []}

    def factory(text, voice):
        i = min(calls["n"], len(behaviours) - 1)
        calls["n"] += 1
        calls["voices"].append(voice)
        return FakeComm(behaviours[i])

    prov = EdgeTTSProvider(communicate_factory=factory, duration_fn=lambda p: 1.25,
                           sleep_fn=lambda s: calls["sleeps"].append(s), **kw)
    return prov, calls


async def ok(path):
    open(path, "wb").write(b"fake-audio")


async def boom(path):
    raise ConnectionError("mạng hỏng")


async def hang(path):
    await asyncio.sleep(5)


def test_is_a_provider():
    assert issubclass(EdgeTTSProvider, TTSProvider)


def test_success_returns_duration_and_writes_file(tmp_path):
    prov, calls = make_provider([ok])
    out = tmp_path / "a.mp3"
    assert prov.synthesize("xin chào", out) == 1.25
    assert out.exists() and calls["n"] == 1


def test_retries_then_succeeds(tmp_path):
    prov, calls = make_provider([boom, boom, ok], max_attempts=3, backoff_s=0.5)
    assert prov.synthesize("xin chào", tmp_path / "a.mp3") == 1.25
    assert calls["n"] == 3 and calls["sleeps"] == [0.5, 1.0]


def test_gives_up_after_max_attempts(tmp_path):
    prov, calls = make_provider([boom], max_attempts=2)
    with pytest.raises(TTSError):
        prov.synthesize("xin chào", tmp_path / "a.mp3")
    assert calls["n"] == 2
    assert not (tmp_path / "a.mp3").exists()


def test_timeout_is_enforced_and_retried(tmp_path):
    prov, calls = make_provider([hang, ok], timeout_s=0.05, max_attempts=2)
    assert prov.synthesize("xin chào", tmp_path / "a.mp3") == 1.25
    assert calls["n"] == 2


def test_empty_output_counts_as_failure(tmp_path):
    async def empty(path):
        open(path, "wb").close()

    prov, _ = make_provider([empty], max_attempts=1)
    with pytest.raises(TTSError):
        prov.synthesize("xin chào", tmp_path / "a.mp3")


def test_empty_text_rejected(tmp_path):
    prov, _ = make_provider([ok])
    with pytest.raises(ValueError):
        prov.synthesize("   ", tmp_path / "a.mp3")


def test_voice_resolution():
    assert resolve_voice(None) == cfg.DEFAULT_VOICE
    assert resolve_voice("namminh") == "vi-VN-NamMinhNeural"
    assert resolve_voice("vi-VN-HoaiMyNeural") == "vi-VN-HoaiMyNeural"
    with pytest.raises(ValueError):
        resolve_voice("en-US-JennyNeural")


def test_voice_passed_to_factory(tmp_path):
    prov, calls = make_provider([ok])
    prov.synthesize("xin chào", tmp_path / "a.mp3", voice="namminh")
    assert calls["voices"] == ["vi-VN-NamMinhNeural"]


def test_estimate_duration_scales_with_words():
    assert estimate_duration_s("một hai ba bốn năm sáu bảy tám chín mười") > estimate_duration_s("xin chào")
    assert estimate_duration_s("") >= cfg.MIN_ESTIMATE_S


def test_words_per_sec_defined_for_both_voices_and_resolves_names():
    assert set(cfg.TTS_WORDS_PER_SEC_BY_VOICE) == set(cfg.VOICES)
    assert voice_key("vi-VN-NamMinhNeural") == "namminh" and voice_key(None) == "hoaimy"
    assert words_per_sec("hoaimy") == cfg.TTS_WORDS_PER_SEC_BY_VOICE["hoaimy"]
    assert words_per_sec("vi-VN-NamMinhNeural") == cfg.TTS_WORDS_PER_SEC_BY_VOICE["namminh"]
    assert words_per_sec() == min(cfg.TTS_WORDS_PER_SEC_BY_VOICE.values())
    with pytest.raises(ValueError):
        words_per_sec("en-US-JennyNeural")


# Độ dài audio edge-tts THẬT (tổng 5 cảnh, từ report.json, ở 480p) và số từ lời thoại hiện tại.
MEASURED = [
    ("pythagoras", "hoaimy", 166, 54.096),
    ("vector_add", "hoaimy", 165, 49.944),
    ("area_curve", "namminh", 170, 51.120),
]


@pytest.mark.parametrize("name,voice,words,measured_s", MEASURED)
def test_estimate_is_conservative_against_measured_audio(name, voice, words, measured_s):
    est = words / words_per_sec(voice)
    assert est >= measured_s, f"{name}: ước lượng {est:.1f}s thấp hơn đo thật {measured_s}s"
    assert est <= measured_s * 1.15, f"{name}: ước lượng {est:.1f}s dư quá 15%"


def test_max_words_for_uses_voice_rate():
    assert max_words_for(56, "hoaimy") == int(56 * cfg.TTS_WORDS_PER_SEC_BY_VOICE["hoaimy"])
    assert max_words_for(56, "namminh") > max_words_for(56, "hoaimy")
    assert estimate_duration_s(" ".join(["từ"] * max_words_for(56, "hoaimy")), "hoaimy") <= 56
