# pipeline/ (G1): Manim + TTS + ghép video

Chạy từ thư mục gốc repo (cha của `pipeline/`), trong PowerShell.

Khi sửa code Python không cần build lại image: gắn thư mục nguồn vào container bằng
`-v "${PWD}/pipeline:/app/pipeline"`. `--memory=5g` giữ giới hạn RAM cho container: nếu vượt thì
chỉ container bị dừng (mã 137) chứ Docker Desktop không sập.

```powershell
$run = 'docker run --rm --memory=5g -v "${PWD}/pipeline:/app/pipeline" -v "${PWD}/out:/app/out" toan-pipeline'

# 1) test không cần Manim (nhóm 1: nhanh, nhẹ). test_sandbox_child_render.py cần Manim nên thuộc nhóm 2
iex "$run python -m pytest pipeline/tests --ignore=pipeline/tests/test_manim_scenes.py --ignore=pipeline/tests/test_sandbox_child_render.py -v"
# 2) test cần Manim (nhóm 2 gồm test_manim_scenes.py và test_sandbox_child_render.py)
iex "$run python -m pytest pipeline/tests/test_manim_scenes.py pipeline/tests/test_sandbox_child_render.py -v"
#    chạy từng phần để theo dõi RAM (tùy chọn):
iex "$run python -m pytest pipeline/tests/test_manim_scenes.py -k 'not renders and not resolution' -v"
iex "$run python -m pytest pipeline/tests/test_manim_scenes.py -k 'resolution' -v"
iex "$run python -m pytest pipeline/tests/test_manim_scenes.py -k 'renders' -v"
# 3) render
iex "$run python -m pipeline.cli smoke --quality both"
iex "$run python -m pipeline.cli render-example pythagoras --quality 480p"
iex "$run python -m pipeline.cli render-example all --quality both"
# 4) test edge-tts thật (cần mạng)
iex "$run python -m pytest pipeline/tests -m network -v"
# 5) ghim phụ thuộc (ADR-011), chỉ khi các bước trên đạt
docker run --rm toan-pipeline pip freeze | Out-File -Encoding ascii pipeline/requirements.txt
```

Không có mạng: thêm `--no-tts` cho `render-example` (audio im lặng, độ dài ƯỚC LƯỢNG; không dùng để nghiệm thu).
Kết quả mỗi video: `out/<tên>/<480p|720p>/final.mp4`, `frame_title.png`, và `out/<tên>/report.json`
(thời gian render từng cảnh, độ dài video/audio, độ lệch, drift, số vi phạm vượt khung).

## Bộ đánh giá biểu thức và sandbox container (ADR-029, ADR-030, REPLY ESC-G2-3)

- `safe_expr.py`: hàm số do LLM điền (`expr`, ví dụ `"x^2-1"`) được kiểm bằng danh sách cho phép, tự duyệt cây AST,
  KHÔNG dùng eval/exec/compile/sympify. Công thức TeX hiển thị và giá trị vẽ sinh từ cùng một cây.
  `scene_lib/curve_params.py` kiểm tham số của `AreaUnderCurve` và `GraphFunction` trước khi dựng cảnh.
- Mã do LLM sinh chỉ render trong container riêng (không khóa API, không mạng, không đặc quyền, chỉ một thư mục tạm).
  Mã LLM chỉ được `exec` ở MỘT chỗ: `sandbox_child.py` (có test tĩnh khóa quy tắc này).
  - `sandbox_run.py`: dựng lệnh `docker run` và logic chạy (cờ TeX mặc định `openin_any=a`, `openout_any=p`).
  - `sandbox_engine.py`: khởi chạy container qua Docker Engine API (unix socket, chỉ thư viện chuẩn). Docker socket
    chỉ gắn vào container ĐIỀU PHỐI, không bao giờ vào container sandbox. Chưa kiểm chứng trong Docker thật.
  - `sandbox_child.py` (chạy trong container, ghi thêm đỉnh RAM/pids), `sandbox_io.py` (hợp đồng tệp, bộ đọc chặn symlink),
    `sandbox_probe.py` (chứng minh cách ly).
- Mã sandbox dùng bản ĐÃ DỰNG SẴN trong image, nên sau khi sửa code phải build lại trước khi chạy hai script dưới đây:

```powershell
docker build -t toan-pipeline pipeline
# Cách ly (docker CLI) + render thật + đo tài nguyên và đề xuất. Cuối log phải có `KET QUA: DAT`.
# Thêm -SkipRender để chỉ chạy phần cách ly và giới hạn RAM (nhanh, không render).
powershell -ExecutionPolicy Bypass -File .\pipeline\scripts\check_isolation.ps1 *>&1 | Out-File -Encoding utf8 test_isolation.log
# Chạy tay phương án B: container điều phối (gắn docker.sock, có khóa giả) khởi chạy sandbox qua Engine API.
powershell -ExecutionPolicy Bypass -File .\pipeline\scripts\run_engine_demo.ps1 *>&1 | Out-File -Encoding utf8 test_engine.log
```
