import ast
import re
from pathlib import Path

import pytest

from pipeline import config as cfg
from pipeline.examples import get_spec, names
from pipeline.examples.scripts import EXAMPLES
from pipeline.tts import estimate_duration_s, normalize_for_tts

EX_DIR = Path(__file__).resolve().parents[1] / "examples"
RAW_SYMBOLS = re.compile(r"[+=^/*×÷√∫π%°²³<>≤≥≠\\$]")


def test_three_examples_with_four_or_five_scenes():
    assert len(EXAMPLES) == 3
    for e in EXAMPLES.values():
        assert 4 <= len(e.scenes) <= 5, e.name


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_narration_is_already_normalized(name):
    for s in get_spec(name).scenes:
        assert not RAW_SYMBOLS.search(s.narration), s.narration
        assert normalize_for_tts(s.narration) == " ".join(s.narration.split())


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_estimated_total_duration_in_range(name):
    """ƯỚC LƯỢNG theo số từ; độ dài thật phải đo bằng ffprobe sau khi chạy TTS thật."""
    spec = get_spec(name)
    total = sum(estimate_duration_s(s.narration, spec.voice) for s in spec.scenes)
    assert cfg.EXAMPLE_MIN_S <= total <= cfg.EXAMPLE_MAX_S - cfg.EXAMPLE_ESTIMATE_MARGIN_S, total


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_scene_classes_exist_in_module_source(name):
    spec = get_spec(name)
    tree = ast.parse((EX_DIR / f"{spec.module}.py").read_text(encoding="utf-8"))
    have = {n.name for n in tree.body if isinstance(n, ast.ClassDef)}
    assert {s.scene_class for s in spec.scenes} <= have


def test_lookup_accepts_hyphen_and_rejects_unknown():
    assert get_spec("area-curve").name == "area_curve"
    with pytest.raises(KeyError):
        get_spec("khong-co")
    assert names() == sorted(EXAMPLES)
