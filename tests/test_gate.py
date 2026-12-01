"""Cổng thời lượng (ADR-027): thuần Python."""
import pytest

from pipeline import config as cfg
from pipeline import gate
from pipeline.gate import FAIL, PAD, PASS, REPLAN, decide_duration


def five(total):
    return [total / 5] * 5


@pytest.mark.parametrize("total", [45.0, 50.0, 53.7, 59.0])
def test_pass_inside_range_inclusive(total):
    r = decide_duration(five(total))
    assert r.verdict == PASS and r.ok and r.pad_s == ()


@pytest.mark.parametrize("total", [43.0, 43.5, 44.0, 44.99])
def test_pad_between_floor_and_min(total):
    r = decide_duration(five(total))
    assert r.verdict == PAD and r.ok
    assert all(0 < p <= cfg.PAD_MAX_PER_SCENE_S + 1e-9 for p in r.pad_s)
    assert sum(r.pad_s) <= cfg.PAD_MAX_TOTAL_S + 1e-9
    assert sum(r.scene_durations(five(total))) >= cfg.VIDEO_MIN_S - 1e-9


def test_pad_with_four_scenes_at_floor_hits_exactly_max_per_scene():
    r = decide_duration([43.0 / 4] * 4)
    assert r.verdict == PAD and max(r.pad_s) == pytest.approx(0.5)
    assert sum(r.scene_durations([43.0 / 4] * 4)) >= 45.0 - 1e-9


@pytest.mark.parametrize("total", [30.0, 42.99, 59.01, 75.0])
def test_replan_when_outside_and_calls_left(total):
    r = decide_duration(five(total))
    assert r.verdict == REPLAN and not r.ok


def test_replan_words_delta_uses_measured_speed():
    # 150 từ trong 42 s (3,57 từ/s): đích 52 s -> thêm (52-42)*3,57 = 36 từ
    r = decide_duration([8.4] * 5, words=[30] * 5)
    assert r.verdict == REPLAN and r.words_delta == 36
    # 200 từ trong 66,7 s (3,0 từ/s): bớt (52-66,7)*3,0 = -44 từ
    r2 = decide_duration([13.34] * 5, words=[40] * 5)
    assert r2.verdict == REPLAN and r2.words_delta < 0


def test_fail_after_one_audio_replan():
    r = decide_duration(five(40.0), audio_replans_used=1)
    assert r.verdict == FAIL and "hết lượt" in r.reason


def test_fail_when_planner_call_budget_exhausted_even_if_no_replan_used():
    r = decide_duration(five(40.0), planner_calls_used=cfg.PLANNER_MAX_CALLS)
    assert r.verdict == FAIL


def test_pad_range_not_reachable_falls_through_to_replan():
    # 2 cảnh, thiếu 1,9 s: 0,95 s mỗi cảnh vượt trần 0,5 -> không pad được
    r = decide_duration([21.55, 21.55])
    assert r.verdict == REPLAN


def test_scene_durations_adds_pad():
    r = decide_duration([8.8] * 5)  # 44 s
    assert r.verdict == PAD
    assert r.scene_durations([8.8] * 5) == [pytest.approx(8.8 + p) for p in r.pad_s]


def test_invalid_input():
    with pytest.raises(ValueError):
        decide_duration([])
    with pytest.raises(ValueError):
        decide_duration([10.0, 10.0], words=[30])


def test_file_total_warning_adr027():
    assert gate.file_total_warning(51.9) is None
    assert gate.file_total_warning(45.0) is None and gate.file_total_warning(60.0) is None
    assert "ngoài" in gate.file_total_warning(60.3)
    assert "ngoài" in gate.file_total_warning(44.0)


def test_feedback_mentions_total_and_per_scene_and_direction():
    r = decide_duration([8.4] * 5, words=[30] * 5)
    msg = gate.build_replan_feedback([8.4] * 5, [30] * 5, r)
    assert "42.0 giây" in msg and "scene_5: 30 từ" in msg and "THÊM" in msg
    r2 = decide_duration([13.34] * 5, words=[40] * 5)
    assert "BỚT" in gate.build_replan_feedback([13.34] * 5, [40] * 5, r2)


def test_gate_constants_match_adr027():
    assert (cfg.VIDEO_MIN_S, cfg.AUDIO_MAX_S, cfg.VIDEO_MAX_S) == (45.0, 59.0, 60.0)
    assert cfg.AUDIO_PAD_FLOOR_S == 43.0 and cfg.PAD_MAX_PER_SCENE_S == 0.5 and cfg.PAD_MAX_TOTAL_S == 2.0
    assert cfg.PLANNER_MAX_CALLS == 3 and cfg.AUDIO_GATE_MAX_REPLANS == 1


def test_three_g1_examples_pass_the_gate():
    for total in (51.120, 54.096, 49.944):   # Σ audio_s của 3 report G1 (Việc 0)
        assert decide_duration(five(total)).verdict == PASS
