# pipeline/ (G1): Manim + TTS + ghép video

Chạy từ thư mục gốc repo (cha của `pipeline/`).

```bash
docker build -t toan-pipeline pipeline/
docker run --rm toan-pipeline python -m pytest pipeline/tests -m "not network" -v
docker run --rm -v "$PWD/out:/app/out" toan-pipeline python -m pipeline.cli smoke --quality both
docker run --rm -v "$PWD/out:/app/out" toan-pipeline python -m pipeline.cli render-example all --quality both
# sau khi build + test thành công lần đầu: ghim phụ thuộc (ADR-011)
docker run --rm toan-pipeline pip freeze > pipeline/requirements.txt
```

Không có mạng: thêm `--no-tts` (audio im lặng, độ dài ƯỚC LƯỢNG). Test cần mạng thật: `-m network`.
Kết quả mỗi video: `out/<tên>/<480p|720p>/final.mp4`, `frame_title.png`, và `out/<tên>/report.json`
(thời gian render từng cảnh, độ dài video/audio, độ lệch).
