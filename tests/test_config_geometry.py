import pytest

from pipeline import config as cfg
from pipeline.scene_lib.geometry import (clamp_center, overflow_of_box, region_center,
                                         region_size, shrink_factor)


def test_frame_is_16_9_and_matches_spec():
    assert cfg.FRAME_H == 8.0
    assert abs(cfg.FRAME_W - 14.22) < 0.01


def test_safe_area_respects_min_margin():
    assert abs(cfg.SAFE_X - (cfg.FRAME_W / 2 - 0.4)) < 1e-9
    assert abs(cfg.SAFE_Y - (cfg.FRAME_H / 2 - 0.4)) < 1e-9


def test_left_right_regions_do_not_overlap_and_stay_inside_safe_area():
    lx0, lx1, ly0, ly1 = cfg.LEFT_REGION
    rx0, rx1, ry0, ry1 = cfg.RIGHT_REGION
    assert lx1 < 0 < rx0
    assert lx0 >= -cfg.SAFE_X and rx1 <= cfg.SAFE_X
    assert ly1 <= cfg.BODY_TOP < cfg.SAFE_Y
    assert ly0 >= -cfg.SAFE_Y


def test_region_helpers():
    w, h = region_size(cfg.LEFT_REGION)
    assert w > 6 and h > 5
    cx, cy = region_center(cfg.RIGHT_REGION)
    assert cx > 0


def test_shrink_factor_only_shrinks():
    assert shrink_factor(1, 1, cfg.LEFT_REGION) == 1.0
    assert shrink_factor(100, 1, cfg.LEFT_REGION) < 1.0


def test_overflow_of_box():
    assert overflow_of_box(-1, 1, -1, 1) == 0.0
    assert overflow_of_box(-1, cfg.SAFE_X + 0.5, -1, 1) == pytest.approx(0.5)


def test_clamp_center_keeps_object_inside_region():
    cx, cy = clamp_center(100, 100, 2, 2, cfg.LEFT_REGION)
    assert cx + 1 <= cfg.LEFT_REGION[1] + 1e-9 and cy + 1 <= cfg.LEFT_REGION[3] + 1e-9
