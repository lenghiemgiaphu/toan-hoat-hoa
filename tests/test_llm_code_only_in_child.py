"""Khóa quy tắc (REPLY ESC-G2-3, quyết định 1): mã do LLM sinh chỉ được thực thi trong sandbox_child.py, bên trong container.
Test TĨNH bằng AST trên mọi mô-đun của pipeline (trừ tests/ và scripts/). Thuần Python, không cần Manim.

Đây là LỚP RÀO CHO NGƯỜI VIẾT MÃ, không phải ranh giới bảo mật: ai thêm exec/eval/render_scene hay chạy tiến trình ở chỗ khác
sẽ làm test đỏ và phải sửa danh sách cho phép bên dưới một cách có chủ ý (và giải thích trong báo cáo)."""
import ast
from pathlib import Path

import pytest

import pipeline

PKG = Path(pipeline.__file__).resolve().parent
SKIP_DIRS = {"tests", "scripts", "__pycache__", "fonts"}

CHILD = "sandbox_child.py"
# Mô-đun được phép tham chiếu render_scene / dry_run: định nghĩa (render.py), nơi chạy mã LLM (sandbox_child.py) và CLI chạy
# cảnh VIẾT TAY (smoke, mẫu cảnh với tham số mặc định, ví dụ), không bao giờ nhận mã LLM.
RENDER_REF_ALLOWED = {"render.py", CHILD, "cli.py"}
SUBPROCESS_ALLOWED = {"media.py", "sandbox_run.py", "sandbox_probe.py"}      # ffmpeg/ffprobe, docker CLI, probe `sleep`
DYNAMIC_IMPORT_ALLOWED = {"examples/__init__.py"}                             # nạp mô-đun ví dụ viết tay theo tên trong registry cố định
SCENE_FILE_ALLOWED = {"sandbox_io.py", CHILD}                                 # định nghĩa + ghi (sandbox_io), đọc và chạy (child)
OS_EXEC_ATTRS = {"system", "popen", "execv", "execve", "execl", "execle", "execlp", "execvp", "execvpe", "spawnl", "spawnv",
                 "spawnvp", "spawnlp", "posix_spawn", "fork", "forkpty"}


def modules():
    out = {}
    for path in PKG.rglob("*.py"):
        rel = path.relative_to(PKG)
        if set(rel.parts) & SKIP_DIRS:
            continue
        out[rel.as_posix()] = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return out


def scan(tree: ast.AST) -> dict:
    """Những gì một mô-đun làm, rút từ AST."""
    r = {"exec": 0, "eval": 0, "compile": 0, "dunder_import": 0, "names": set(), "imports": set(), "os_exec": [],
         "importlib_call": 0}
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            if n.func.id in ("exec", "eval", "compile"):
                r[n.func.id] += 1
            if n.func.id == "__import__":
                r["dunder_import"] += 1
            if n.func.id == "import_module":
                r["importlib_call"] += 1
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            if n.func.attr in ("import_module", "__import__"):
                r["importlib_call"] += 1
            if isinstance(n.func.value, ast.Name) and n.func.value.id in ("os", "posix") and n.func.attr in OS_EXEC_ATTRS:
                r["os_exec"].append(n.func.attr)
        if isinstance(n, ast.Name):
            r["names"].add(n.id)
        if isinstance(n, ast.Attribute):
            r["names"].add(n.attr)
        if isinstance(n, ast.alias):
            r["names"].add(n.asname or n.name.split(".")[-1])
        if isinstance(n, ast.Import):
            r["imports"] |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            r["imports"].add(n.module or "")
            r["imports"] |= {f"{n.module or ''}.{a.name}" for a in n.names}
    return r


SCANS = {name: scan(tree) for name, tree in modules().items()}


def test_scanner_sees_the_expected_modules():
    assert CHILD in SCANS and "sandbox.py" in SCANS and "render.py" in SCANS and "examples/__init__.py" in SCANS
    assert not any(k.startswith("tests/") or k.startswith("scripts/") for k in SCANS)


def test_scanner_detects_violations_in_synthetic_code():
    """Tự kiểm: bộ quét phải bắt được cái nó cần bắt (tránh test xanh vì quét hỏng)."""
    bad = scan(ast.parse("exec(code)\neval(x)\ncompile(s, 'a', 'exec')\n__import__('os')\nimport os\nos.system('ls')\n"
                         "render_scene(f)\nimportlib.import_module(n)\nfrom pipeline.sandbox_child import main\n"))
    assert (bad["exec"], bad["eval"], bad["compile"], bad["dunder_import"]) == (1, 1, 1, 1)
    assert bad["os_exec"] == ["system"] and "render_scene" in bad["names"] and bad["importlib_call"] == 1
    assert "pipeline.sandbox_child" in bad["imports"]
    ok = scan(ast.parse("import re\nre.compile('x')\nast.parse('1')\n_compile(x)\n"))
    assert (ok["exec"], ok["eval"], ok["compile"]) == (0, 0, 0)


def test_exec_and_eval_only_in_sandbox_child():
    offenders = {n: (s["exec"], s["eval"]) for n, s in SCANS.items() if n != CHILD and (s["exec"] or s["eval"])}
    assert offenders == {}, offenders
    assert SCANS[CHILD]["exec"] == 1 and SCANS[CHILD]["eval"] == 0


def test_builtin_compile_only_in_sandbox_child():
    offenders = {n: s["compile"] for n, s in SCANS.items() if n != CHILD and s["compile"]}
    assert offenders == {}, offenders
    assert SCANS[CHILD]["compile"] == 1


def test_no_dunder_import_anywhere():
    assert {n for n, s in SCANS.items() if s["dunder_import"]} == set()


def test_render_scene_and_dry_run_only_where_allowed():
    offenders = {n for n, s in SCANS.items() if ({"render_scene", "dry_run"} & s["names"]) and n not in RENDER_REF_ALLOWED}
    assert offenders == set(), offenders
    assert {"render_scene"} <= SCANS[CHILD]["names"]


def test_cli_renders_only_handwritten_scenes():
    names = SCANS["cli.py"]["names"]
    assert not ({"check_code", "read_job", "SCENE_FILE", "sandbox_child", "sandbox_io", "exec", "eval"} & names)
    assert not any(i.startswith("pipeline.sandbox") for i in SCANS["cli.py"]["imports"])


def test_only_expected_modules_start_processes():
    offenders = {n for n, s in SCANS.items() if "subprocess" in s["imports"] and n not in SUBPROCESS_ALLOWED}
    assert offenders == set(), offenders
    assert {n: s["os_exec"] for n, s in SCANS.items() if s["os_exec"]} == {}


def test_dynamic_imports_only_for_the_fixed_example_registry():
    offenders = {n for n, s in SCANS.items() if (s["importlib_call"] or "importlib" in s["imports"]
                                                 or "runpy" in s["imports"] or "imp" in s["imports"]) and n not in DYNAMIC_IMPORT_ALLOWED}
    assert offenders == set(), offenders


def test_scene_source_file_is_only_touched_by_io_and_child():
    offenders = {n for n, s in SCANS.items() if "SCENE_FILE" in s["names"] and n not in SCENE_FILE_ALLOWED}
    assert offenders == set(), offenders


def test_nothing_imports_sandbox_child_so_the_exec_path_is_never_loaded_by_the_orchestrator():
    offenders = {n for n, s in SCANS.items() if n != CHILD and any(i.endswith("sandbox_child") or i.endswith("sandbox_child.main")
                                                                 or ".sandbox_child." in i for i in s["imports"])}
    assert offenders == set(), offenders


def test_exec_in_child_is_guarded_by_static_check_and_compiled_from_checked_source():
    tree = ast.parse((PKG / CHILD).read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_build_factory")
    calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
    check = next(c for c in calls if isinstance(c.func, ast.Name) and c.func.id == "check_code")
    ex = next(c for c in calls if isinstance(c.func, ast.Name) and c.func.id == "exec")
    assert check.lineno < ex.lineno
    # exec(compile(source, ...)): đối số của exec là compile() trên CHÍNH biến `source` vừa được check_code kiểm
    inner = ex.args[0]
    assert isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name) and inner.func.id == "compile"
    assert isinstance(inner.args[0], ast.Name) and inner.args[0].id == "source"
    assert isinstance(check.args[0], ast.Name) and check.args[0].id == "source"
    # giữa check_code và exec có nhánh `if not <kết quả>.ok: raise ...`
    guards = [n for n in ast.walk(fn) if isinstance(n, ast.If) and isinstance(n.test, ast.UnaryOp) and isinstance(n.test.op, ast.Not)
              and any(isinstance(b, ast.Raise) for b in n.body) and check.lineno <= n.lineno < ex.lineno]
    assert guards, "thiếu nhánh chặn mã không qua kiểm tĩnh trước khi exec"
    # không ai gán lại `source` giữa lúc kiểm và lúc exec
    reassigned = [n for n in ast.walk(fn) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "source" for t in n.targets)
                  and check.lineno < n.lineno < ex.lineno]
    assert reassigned == []
