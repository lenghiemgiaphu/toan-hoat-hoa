import pytest

from pipeline.tts import normalize_for_tts

CASES = [
    ("x^2 + y^2 = z^2", "x bình phương cộng y bình phương bằng z bình phương"),
    ("a^3", "a lập phương"),
    ("x²", "x bình phương"),
    ("2^10", "2 mũ 10"),
    ("x^{n}", "x mũ n"),
    ("2 + 3", "2 cộng 3"),
    ("5 - 2", "5 trừ 2"),
    ("x = -3", "x bằng âm 3"),
    ("3 - -2", "3 trừ âm 2"),
    ("4 * 5", "4 nhân 5"),
    ("6 ÷ 3", "6 chia 3"),
    ("3/4", "3 phần 4"),
    ("(a+b)/(c+d)", "(a cộng b) phần (c cộng d)"),
    ("\\frac{1}{2}", "1 phần 2"),
    ("3.14", "3,14"),
    ("2.5 + 0.5", "2,5 cộng 0,5"),
    ("1.000.000", "1000000"),
    ("π r^2", "pi r bình phương"),
    ("sqrt(2)", "căn bậc hai của 2"),
    ("√9", "căn bậc hai của 9"),
    ("√(x+1)", "căn bậc hai của x cộng 1 hết căn"),
    ("∫_0^1 x^2 dx", "tích phân từ 0 đến 1 của x bình phương đê x"),
    ("∫ f(x) dx", "tích phân f(x) đê x"),
    ("a ≤ b", "a nhỏ hơn hoặc bằng b"),
    ("45–60 giây", "45 đến 60 giây"),
    ("50%", "50 phần trăm"),
    ("tam-giác", "tam giác"),
    ("và/hoặc", "và/hoặc"),
    ("$x^2$", "x bình phương"),
    ("", ""),
]


@pytest.mark.parametrize("raw,expected", CASES)
def test_normalize(raw, expected):
    assert normalize_for_tts(raw) == expected


@pytest.mark.parametrize("raw,_", CASES)
def test_idempotent(raw, _):
    once = normalize_for_tts(raw)
    assert normalize_for_tts(once) == once


def test_plain_vietnamese_sentence_unchanged_apart_from_whitespace():
    s = "Hôm nay chúng ta học định lý Pythagoras."
    assert normalize_for_tts("  " + s + "  ") == s


def test_case_count_is_at_least_15():
    assert len(CASES) >= 15


SLASH_AFTER_EXPONENT = [
    ("3^3/3", "3 lập phương chia 3"),
    ("x^2/2", "x bình phương chia 2"),
    ("2^10/4", "2 mũ 10 chia 4"),
    ("(x+1)^2/3", "(x cộng 1) bình phương chia 3"),
    ("a^n / b", "a mũ n chia b"),
    ("3^3/3 + 1/2", "3 lập phương chia 3 cộng 1 phần 2"),
]


@pytest.mark.parametrize("raw,expected", SLASH_AFTER_EXPONENT)
def test_slash_after_exponent_reads_chia(raw, expected):
    """'/' ngay sau số mũ là phép chia, đọc 'chia' (không phải 'phần', không để lại dấu '/')."""
    out = normalize_for_tts(raw)
    assert out == expected
    assert "/" not in out


@pytest.mark.parametrize("raw,expected", [("3/4", "3 phần 4"), ("x/2", "x phần 2"), ("(a+b)/(c+d)", "(a cộng b) phần (c cộng d)")])
def test_plain_fraction_still_reads_phan(raw, expected):
    assert normalize_for_tts(raw) == expected
