# pipeline/ (G1): Manim + TTS + ghép video

Chạy từ thư mục gốc repo (cha của `pipeline/`), trong PowerShell.

Khi sửa code Python không cần build lại image: gắn thư mục nguồn vào container bằng
`-v "${PWD}/pipeline:/app/pipeline"`. `--memory=5g` giữ giới hạn RAM cho container: nếu vượt thì
chỉ container bị dừng (mã 137) chứ Docker Desktop không sập.

```powershell
$run = 'docker run --rm --memory=5g -v "${PWD}/pipeline:/app/pipeline" -v "${PWD}/out:/app/out" toan-pipeline'

# 1) test không cần Manim (nhanh, nhẹ)
iex "$run python -m pytest pipeline/tests -m 'not manim and not network' -v"
# 2) test cần Manim, chạy lần lượt từng nhóm để theo dõi RAM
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
