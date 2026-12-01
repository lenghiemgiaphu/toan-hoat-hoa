"""errors.py (phân loại) và attempts.py (JSONL). Thuần Python."""
import json
import threading

import pytest

from pipeline import attempts as at
from pipeline import errors as er

TB = "Traceback (most recent call last):\n  File \"scene.py\", line 9, in construct\n    {line}\n{exc}\n"


def tb(exc, line="self.play(x)"):
    return TB.format(line=line, exc=exc)


@pytest.mark.parametrize("stderr,expected", [
    (tb("AttributeError: 'Scene_1' object has no attribute 'foo'"), er.API_HALLUCINATION),
    (tb("NameError: name 'ShowCreation' is not defined"), er.API_HALLUCINATION),
    (tb("TypeError: Circle.__init__() got an unexpected keyword argument 'colour'"), er.API_HALLUCINATION),
    (tb("ImportError: cannot import name 'TexMobject' from 'manim'"), er.API_HALLUCINATION),
    (tb("ValueError: latex error converting to dvi. See log output above"), er.LATEX_ERROR),
    ("! Undefined control sequence.\nl.5 \\foo\n" + tb("ValueError: latex error converting to dvi"), er.LATEX_ERROR),
    ("! LaTeX Error: File `x.sty' not found.", er.LATEX_ERROR),
    ("! Missing $ inserted.", er.LATEX_ERROR),
    (tb("MemoryError"), er.OOM),
    ("terminate called after throwing an instance of 'std::bad_alloc'", er.OOM),
    (tb("ZeroDivisionError: division by zero"), er.OTHER),
    ("", er.OTHER),
])
def test_classify_by_stderr(stderr, expected):
    assert er.classify(stderr, returncode=1) == expected


def test_priority_and_flags():
    assert er.classify("", timed_out=True) == er.TIMEOUT
    assert er.classify(tb("MemoryError"), timed_out=True) == er.TIMEOUT          # TIMEOUT thắng
    assert er.classify("", returncode=-9) == er.OOM and er.classify("", returncode=137) == er.OOM
    assert er.classify(tb("AttributeError: x") + "! LaTeX Error: y") == er.LATEX_ERROR   # LaTeX thắng API
    assert er.classify("", returncode=0, timing_overflow=True) == er.TIMING_OVERFLOW
    assert er.classify(tb("NameError: n"), timing_overflow=True) == er.API_HALLUCINATION  # lỗi thật thắng cờ trễ


def test_last_exception_uses_final_traceback_only():
    two = tb("KeyError: 'a'") + "\nDuring handling of the above exception, another exception occurred:\n\n" + tb("AttributeError: z")
    assert er.last_exception_type(two) == "AttributeError"
    assert er.last_exception_type("không có traceback") is None


def test_evidence_tail_40_lines():
    text = "\n".join(f"dòng {i}" for i in range(100))
    out = er.evidence_tail(text).splitlines()
    assert len(out) == 40 and out[-1] == "dòng 99" and out[0] == "dòng 60"


def test_every_class_has_public_code_and_duration_gate_not_repairable():
    for c in er.ALL_CLASSES:
        assert er.PUBLIC_CODE[c] == "GENERATION_FAILED"
    assert er.DURATION_GATE not in er.REPAIRABLE and er.LATEX_ERROR in er.REPAIRABLE
    assert {"AST_VIOLATION", "SYNTAX_ERROR", "DURATION_GATE"} <= set(er.ALL_CLASSES)   # Q4


def test_public_view():
    assert er.public_view(er.DURATION_GATE) == ("GENERATION_FAILED", er.PUBLIC_MESSAGE[er.DURATION_GATE])
    code, msg = er.public_view(er.OTHER)
    assert code == "GENERATION_FAILED" and "Traceback" not in msg and "Không tạo được" in msg
    assert er.public_view(er.OTHER, planner_refusal="  Đề này không phải bài toán.  ") == \
        ("INVALID_PROMPT", "Đề này không phải bài toán.")                                   # Q3


# ---- attempts ----
def new_log(tmp_path, **kw):
    return at.AttemptLog(tmp_path / "sub" / "attempts.jsonl", job_id="j1", run_id="r1", config_hash_value="abc",
                         clock=lambda: 1000.0, **kw)


def test_record_writes_full_common_schema_and_creates_dirs(tmp_path):
    log = new_log(tmp_path)
    log.record("codegen", ok=False, scene_idx=2, attempt_no=1, error_class=er.AST_VIOLATION,
               error_text="[AST-02] open", code="x=1", tokens_in=100, tokens_out=50, cost_usd=0.001, model="m")
    rows = at.read_attempts(log.path)
    assert len(rows) == 1 and set(at.COMMON_FIELDS) <= set(rows[0])
    r = rows[0]
    assert r["job_id"] == "j1" and r["run_id"] == "r1" and r["config_hash"] == "abc" and r["ts"] == 1000.0
    assert r["stage"] == "codegen" and r["scene_idx"] == 2 and r["ok"] is False and r["error_class"] == "AST_VIOLATION"
    assert r["code_hash"] == at.code_hash("x=1") and len(r["code_hash"]) == 16
    assert (r["tokens_in"], r["tokens_out"], r["cost_usd"], r["model"]) == (100, 50, 0.001, "m")
    assert r["prompt_version"] == "v1" and r["schema_version"] == 1


def test_tts_row_has_words_audio_voice_and_wps(tmp_path):
    log = new_log(tmp_path)
    log.record("tts", ok=True, scene_idx=2, **at.tts_fields(voice="vi-VN-HoaiMyNeural", words=34, audio_s=10.728))
    r = at.read_attempts(log.path)[0]
    assert r["voice"] == "vi-VN-HoaiMyNeural" and r["words"] == 34 and r["audio_s"] == 10.728
    assert r["words_per_sec"] == pytest.approx(3.169, abs=0.001) and r["pad_s"] == 0.0 and r["tts_provider"] == "edge-tts"


def test_every_failure_must_have_error_class_and_success_must_not(tmp_path):
    log = new_log(tmp_path)
    with pytest.raises(ValueError):
        log.record("render_draft", ok=False)
    with pytest.raises(ValueError):
        log.record("render_draft", ok=True, error_class="OTHER")
    with pytest.raises(ValueError):
        log.record("khong_co", ok=True)
    with pytest.raises(ValueError):
        log.record("plan", ok=True, job_id="x")                      # trường chung không đi qua extra
    assert not log.path.exists() or at.read_attempts(log.path) == []


def test_unicode_preserved_and_one_json_per_line(tmp_path):
    log = new_log(tmp_path)
    log.record("plan", ok=True, note="Định lý Pythagoras\nxuống dòng")
    log.record("plan", ok=True, attempt_no=2)
    raw = log.path.read_text(encoding="utf-8")
    assert "Định lý" in raw and "\\u" not in raw and raw.count("\n") == 2
    assert [r["attempt_no"] for r in at.read_attempts(log.path)] == [1, 2] and log.count == 2


def test_redaction_of_secrets_and_truncation(tmp_path):
    log = new_log(tmp_path)
    secret = "sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUV"
    log.record("render_draft", ok=False, error_class="OTHER", error_text=f"lỗi key={secret} x-worker-token: abc123 " + "z" * 6000)
    r = at.read_attempts(log.path)[0]
    assert secret not in r["error_text"] and "abc123" not in r["error_text"] and "ĐÃ CHE" in r["error_text"]
    assert len(r["error_text"]) <= at.MAX_ERROR_TEXT + 20
    assert at.redact(None) is None


def test_config_hash_is_stable_and_order_insensitive():
    assert at.config_hash({"a": 1, "b": 2}) == at.config_hash({"b": 2, "a": 1})
    assert at.config_hash({"a": 1}) != at.config_hash({"a": 2})


def test_concurrent_writes_do_not_interleave(tmp_path):
    log = new_log(tmp_path)

    def work(i):
        for j in range(25):
            log.record("tts", ok=True, scene_idx=i, attempt_no=j + 1)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    rows = at.read_attempts(log.path)           # ném lỗi nếu dòng nào hỏng
    assert len(rows) == 200 and log.count == 200


def test_stage_names_follow_section_d():
    assert {"plan", "tts", "codegen", "render_draft", "render_final", "audio_gate", "job_summary"} <= set(at.STAGES)
    assert {"verify_math", "lint", "vision"} <= set(at.STAGES)       # tên giữ cho G3
