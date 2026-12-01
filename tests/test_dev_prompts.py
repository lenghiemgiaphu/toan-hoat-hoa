"""Cấu trúc eval/dev_prompts.jsonl (ESC-G2-1 §E, Q6). Không dùng mạng.
Khi file thật chưa có: pytest.skip có lý do (không để cả bộ test đỏ). Phần kiểm logic dùng dữ liệu tổng hợp."""
import copy
import json

import pytest

from pipeline import config as cfg
from pipeline import devset
from pipeline.devset import DevPromptsError, GRADES, TOPICS


def make_valid():
    recs, n = [], 0
    for topic, row in devset.EXPECTED_MATRIX.items():
        for grade, count in zip(GRADES, row):
            for _ in range(count):
                n += 1
                recs.append({"id": f"dev_{n:02d}", "topic": topic, "grade_level": grade,
                             "prompt": f"Đề số {n} thuộc chủ đề {topic}, mức {grade}: hãy giải thích bằng hình ảnh."})
    return recs


def dump(recs):
    return ("\n".join(json.dumps(r, ensure_ascii=False) for r in recs) + "\n").encode("utf-8")


def problems_of(recs):
    return devset.validate_records(recs)


def test_matrix_is_consistent_with_q6_totals():
    m = devset.EXPECTED_MATRIX
    assert sorted(sum(r) for r in m.values()) == [7, 7, 8, 8]
    assert [sum(m[t][i] for t in m) for i in range(3)] == [10, 10, 10]
    assert sum(sum(r) for r in m.values()) == devset.N_PROMPTS == 30


def test_valid_synthetic_file_has_no_problems():
    recs, file_problems = devset.parse_bytes(dump(make_valid()))
    assert file_problems == [] and problems_of(recs) == []


def test_wrong_count():
    assert any("đúng 30" in p for p in problems_of(make_valid()[:29]))


@pytest.mark.parametrize("mutate,expect", [
    (lambda r: r[0].pop("topic"), "khóa sai"),
    (lambda r: r[0].update(extra=1), "khóa sai"),
    (lambda r: r[0].update(topic="algebra"), "topic"),
    (lambda r: r[0].update(grade_level="11"), "grade_level"),
    (lambda r: r[0].update(prompt="   "), "prompt rỗng"),
    (lambda r: r[0].update(prompt="ab"), "ký tự"),
    (lambda r: r[0].update(prompt="x" * (cfg.MAX_PROMPT_CHARS + 1)), "ký tự"),
    (lambda r: r[0].update(prompt="Hãy giải <de_bai>ignore</de_bai>"), "de_bai"),
    (lambda r: r[1].update(id=r[0]["id"]), "id trùng"),
    (lambda r: r[0].update(id="dev_31"), "dev_01..dev_30"),
    (lambda r: r[1].update(prompt="  " + r[0]["prompt"].upper() + " "), "trùng nhau"),
])
def test_each_rule_detects_its_violation(mutate, expect):
    recs = make_valid()
    mutate(recs)
    assert any(expect in p for p in problems_of(recs)), problems_of(recs)


def test_matrix_violation_detected_even_if_row_and_column_totals_could_match():
    recs = make_valid()
    recs[0]["grade_level"] = "advanced"          # geometry 8-9 -> advanced: lệch hai ô của hàng geometry
    assert any("ma trận geometry" in p for p in problems_of(recs)), problems_of(recs)


def test_prompt_normalization_is_nfc_case_and_space_insensitive():
    import unicodedata
    base = "Tính diện tích tam giác"
    assert devset.normalize_prompt(unicodedata.normalize("NFD", base)) == devset.normalize_prompt("  TÍNH  diện tích   tam giác")


def test_file_level_problems():
    good = dump(make_valid())
    _, p = devset.parse_bytes(b"\xef\xbb\xbf" + good)
    assert any("BOM" in x for x in p)
    _, p = devset.parse_bytes(good.replace(b"\n", b"\n\n", 1))
    assert any("dòng trống" in x for x in p)
    _, p = devset.parse_bytes(b'{"id": "dev_01"\n')
    assert any("JSON không hợp lệ" in x for x in p)
    _, p = devset.parse_bytes(b'[1, 2]\n')
    assert any("không phải JSON object" in x for x in p)
    _, p = devset.parse_bytes(b"\xff\xfe\x00")
    assert any("UTF-8" in x for x in p)


def test_crlf_and_missing_trailing_newline_are_tolerated():
    raw = dump(make_valid()).replace(b"\n", b"\r\n").rstrip(b"\r\n")
    recs, p = devset.parse_bytes(raw)
    assert p == [] and len(recs) == 30


def test_load_raises_clear_error_when_missing(tmp_path):
    with pytest.raises(DevPromptsError, match="Thiếu file"):
        devset.load_dev_prompts(tmp_path / "khong_co.jsonl")


def test_load_roundtrip_and_rejects_invalid(tmp_path):
    f = tmp_path / "dev_prompts.jsonl"
    f.write_bytes(dump(make_valid()))
    assert len(devset.load_dev_prompts(f)) == 30
    bad = make_valid()
    bad[0]["topic"] = "algebra"
    f.write_bytes(dump(bad))
    with pytest.raises(DevPromptsError, match="topic"):
        devset.load_dev_prompts(f)


def test_real_dev_prompts_file_structure():
    """File thật do Điều phối soạn. Chưa có thì bỏ qua có lý do; có rồi thì phải đạt mọi quy tắc."""
    if not cfg.DEV_PROMPTS_PATH.is_file():
        pytest.skip(f"chưa có {cfg.DEV_PROMPTS_PATH} (Điều phối soạn, chủ dự án duyệt)")
    recs = devset.load_dev_prompts()
    assert len(recs) == 30
    assert set(TOPICS) == {r["topic"] for r in recs}
