"""Cấu hình tập trung của pipeline (G1). Mọi hằng số đặt ở đây."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
FONTS_DIR = PACKAGE_DIR / "fonts"
OUTPUT_DIR = Path(os.environ.get("PIPELINE_OUT_DIR", "out"))

# ---- Khung hình Manim (16:9) và vùng an toàn ----
FRAME_H = 8.0
FRAME_W = FRAME_H * 16.0 / 9.0  # 14.2222...
MARGIN = 0.4                    # lề tối thiểu
CENTER_GAP = 0.2                # khe giữa nửa trái / nửa phải (mỗi bên 0.2 từ tâm)
TITLE_BAND_H = 1.0              # dải dưới lề trên dành cho tiêu đề
BOUNDS_TOLERANCE = 0.02         # dung sai khi kiểm tra vượt khung

SAFE_X = FRAME_W / 2 - MARGIN
SAFE_Y = FRAME_H / 2 - MARGIN
BODY_TOP = SAFE_Y - TITLE_BAND_H
BODY_BOTTOM = -SAFE_Y

# Vùng: (x_min, x_max, y_min, y_max)
LEFT_REGION = (-SAFE_X, -CENTER_GAP, BODY_BOTTOM, BODY_TOP)    # hình học
RIGHT_REGION = (CENTER_GAP, SAFE_X, BODY_BOTTOM, BODY_TOP)     # biến đổi đại số
FULL_REGION = (-SAFE_X, SAFE_X, BODY_BOTTOM, BODY_TOP)

# ---- Chữ và màu ----
FONT_VN = "Be Vietnam Pro"
TITLE_FONT_SIZE = 40
BODY_FONT_SIZE = 30
LABEL_FONT_SIZE = 28
MATH_FONT_SIZE = 44
COLOR_TEXT = "#FFFFFF"
COLOR_A = "#58C4DD"      # xanh dương
COLOR_B = "#83C167"      # xanh lá
COLOR_C = "#FFC857"      # vàng cam
COLOR_ACCENT = "#FF6B6B"
COLOR_AXIS = "#B0B0B0"
COLOR_GRAPH = "#58C4DD"
COLOR_AREA = "#83C167"

# ---- Chất lượng render ----
@dataclass(frozen=True)
class Quality:
    name: str
    width: int
    height: int
    fps: int


QUALITY = {
    "480p": Quality("480p", 854, 480, 15),    # nháp (ADR-007)
    "720p": Quality("720p", 1280, 720, 30),   # bản cuối (ADR-007)
}

# ---- Đồng bộ hình - lời ----
DEFAULT_SCENE_S = 8.0
SYNC_TOLERANCE_S = 0.3          # DoD G1: lệch dưới 0,3 giây mỗi cảnh
DRIFT_WARN_S = 0.3              # checkpoint trễ hơn mức này thì ghi nhận
EXAMPLE_MIN_S = 40.0            # DoD G1: mỗi video 40-60 giây
EXAMPLE_MAX_S = 60.0
EXAMPLE_ESTIMATE_MARGIN_S = 4.0  # ước lượng phải thấp hơn trần chừng này vì ước lượng có sai số

# ---- TTS ----
VOICES = {
    "hoaimy": "vi-VN-HoaiMyNeural",
    "namminh": "vi-VN-NamMinhNeural",
}
DEFAULT_VOICE = VOICES["hoaimy"]
TTS_TIMEOUT_S = 30.0
TTS_MAX_ATTEMPTS = 3
TTS_BACKOFF_S = 1.5
# ƯỚC LƯỢNG số từ tiếng Việt đọc được mỗi giây, hiệu chỉnh theo audio edge-tts thật (G1):
#   hoaimy : 189 từ -> 60,91 s = 3,10 | 166 từ -> 54,10 s = 3,07 | 165 từ -> 49,94 s = 3,30
#   namminh: 170 từ -> 51,12 s = 3,33 (CHỈ 1 MẪU; cần thêm mẫu trước khi tin)
# Giá trị dưới đây thấp hơn số đo thấp nhất (hoaimy 3,0; namminh 3,2) để ước lượng luôn dư.
# Đoạn có nhiều chữ số (9, 16, 25...) đọc chậm hơn mức trung bình.
TTS_WORDS_PER_SEC_BY_VOICE = {"hoaimy": 3.0, "namminh": 3.2}
TTS_WORDS_PER_SEC = min(TTS_WORDS_PER_SEC_BY_VOICE.values())  # khi không rõ giọng
MIN_ESTIMATE_S = 2.0

# ---- ffmpeg ----
AUDIO_CODEC = "aac"
AUDIO_BITRATE = "128k"
AUDIO_SAMPLE_RATE = 24000
VIDEO_CRF = 20
VIDEO_PRESET = "veryfast"
FFMPEG_LOGLEVEL = "error"

# =====================================================================
# G2 (ESC-G2-1, ADR-025..028). Mọi ngưỡng của pipeline LLM đặt ở đây.
# =====================================================================

# ---- Cổng thời lượng (ADR-027). Cổng cứng là TỔNG audio_s đo thật sau TTS ----
VIDEO_MIN_S = 45.0               # ADR-007: dưới mức này là video quá ngắn
VIDEO_MAX_S = 60.0               # ADR-007: trần của FILE CUỐI; chỉ ghi nhận và cảnh báo (ADR-027)
AUDIO_MAX_S = 59.0               # ADR-027: trần TẠM của tổng audio_s. File 720p hiện dài hơn tổng cảnh
                                 # 0,84-0,89 s (đã sửa ở media.mux_scene, chờ kiểm trong Docker), nên chừa biên.
AUDIO_PAD_FLOOR_S = 43.0         # [43; 45): thêm khoảng lặng, không gọi LLM
PAD_MAX_PER_SCENE_S = 0.5
PAD_MAX_TOTAL_S = 2.0

# ---- Số từ lời thoại (ADR-020, S2). Chỉ là CẢNH BÁO trừ khi vượt biên rộng ----
SCENE_WORDS_MIN, SCENE_WORDS_MAX = 25, 45
TOTAL_WORDS_MIN, TOTAL_WORDS_MAX = 150, 165
SCENE_WORDS_HARD_MIN, SCENE_WORDS_HARD_MAX = 15, 60      # ngoài khoảng này: trả lại Planner
TOTAL_WORDS_HARD_MIN, TOTAL_WORDS_HARD_MAX = 130, 180

# ---- Planner ----
PLANNER_MAX_CALLS = 3            # S3: tổng số lần gọi Planner mỗi job (ngữ nghĩa + audio gate)
SCRIPT_MIN_SCENES, SCRIPT_MAX_SCENES = 4, 5
SCRIPT_SCHEMA_VERSION = 1        # ADR-025: pipeline thêm vào script_json khi lưu
PROMPT_MIN_CHARS = 5             # khớp CHECK của DB (Q6)
MAX_PROMPT_CHARS = 500
PROMPT_VERSION = os.environ.get("PROMPT_VERSION", "v1")
PROMPTS_DIR = PACKAGE_DIR / "prompts"
# Trong image Docker (context = pipeline/) thư mục eval/ không có sẵn: mount vào /app/eval hoặc đặt DEV_PROMPTS_PATH.
DEV_PROMPTS_PATH = Path(os.environ.get("DEV_PROMPTS_PATH", PACKAGE_DIR.parent / "eval" / "dev_prompts.jsonl"))

# ---- Sandbox (ADR-026, AST-10) ----
SANDBOX_MAX_CODE_LINES = 250
SANDBOX_MAX_CODE_BYTES = 12 * 1024
AUDIO_GATE_MAX_REPLANS = 1       # §C bước 2: hỏi lại Planner đúng 1 lần vì thời lượng (nằm trong PLANNER_MAX_CALLS)

# =====================================================================
# G2 phiên 2 (ADR-029, ADR-030)
# =====================================================================

# ---- Bộ đánh giá biểu thức an toàn (ADR-029). Giới hạn áp TRƯỚC khi phân tích cú pháp ----
EXPR_MAX_CHARS = 120             # độ dài chuỗi tối đa (kiểm trước mọi thao tác khác)
EXPR_MAX_TOKENS = 60             # số token tối đa (số, tên, toán tử, ngoặc)
EXPR_MAX_PAREN_DEPTH = 8         # độ sâu ngoặc lồng tối đa (đếm trước khi ast.parse)
EXPR_MAX_AST_DEPTH = 24          # độ sâu cây AST tối đa, kiểm sau khi phân tích
EXPR_MAX_EXPONENT = 12.0         # |số mũ| tối đa của phép ^ (kiểm tĩnh với số mũ hằng, kiểm lúc tính với số mũ có x)
EXPR_MAX_INT_DIGITS = 7          # tối đa 7 chữ số phần nguyên của một hằng số (< 10^7)
EXPR_MAX_DECIMALS = 6            # tối đa 6 chữ số thập phân của một hằng số
EXPR_CHECK_SAMPLES = 400         # số khoảng chia khi kiểm hàm trên x_range (401 điểm, gồm cả hai đầu mút)
EXPR_Y_TOLERANCE = 1e-9          # dung sai khi so giá trị hàm với y_range
EXPR_INTEGRAL_STEPS = 2000       # số bước (chẵn) của công thức Simpson cho giá trị tích phân hiển thị
CURVE_MAX_SPAN = 20.0            # x_range / y_range không rộng quá 20 đơn vị (usage_rules của GraphFunction)
AREA_MAX_RECTS = 40              # n tối đa của tổng hình chữ nhật (usage_rules của AreaUnderCurve)
AREA_MAX_NS = 3                  # tối đa 3 giá trị n
GRAPH_MAX_POINTS = 4             # tối đa 4 điểm đánh dấu (usage_rules của GraphFunction)

# ---- Chạy mã LLM trong container riêng (ADR-030). Giá trị tài nguyên là TẠM, chưa đo trên máy thật ----
SANDBOX_IMAGE = os.environ.get("SANDBOX_IMAGE", "toan-pipeline")
SANDBOX_USER = "10001:10001"           # người dùng không đặc quyền trong container
SANDBOX_MEMORY_MB = 2048               # TẠM: đo đỉnh RAM thật rồi chỉnh (memory-swap đặt bằng đúng giá trị này)
SANDBOX_PIDS_LIMIT = 512               # TẠM: đếm cả luồng (thread); ffmpeg/numpy mở nhiều luồng
SANDBOX_CPUS = 2.0
SANDBOX_FSIZE_BYTES = 512 * 1024 * 1024  # ulimit fsize: chặn một tệp phình vô hạn (tổng dung lượng thư mục vẫn chưa chặn)
SANDBOX_TMPFS_MB = 512
SANDBOX_TIMEOUT_S = 300.0              # TẠM: thời gian tối đa một lần render cảnh trong container
SANDBOX_LABEL = "toan-sandbox"         # nhãn để dọn container mồ côi
SANDBOX_WORKDIR = "/work"              # thư mục tạm DUY NHẤT được mount vào container
# REPLY ESC-G2-3 câu 5: openin_any=p làm hỏng MathTex (TeX từ chối đọc tệp .tex tuyệt đối do Manim truyền vào; log
# test_isolation.log: "Not reading from /work/media/Tex/....tex"), openin_any=a cho 3/3 render đạt. Giữ openout_any=p.
# Lớp bảo vệ còn lại: bộ lọc token TeX tĩnh (sandbox.tex_violations) + container không mạng, không khóa, chỉ thấy /work.
SANDBOX_TEX_OPENIN = "a"
SANDBOX_TEX_OPENOUT = "p"
SANDBOX_OUTPUT_TAIL_BYTES = 64 * 1024  # chỉ giữ phần đuôi stdout/stderr của container
SANDBOX_MAX_VIDEO_BYTES = 200 * 1024 * 1024  # video đầu ra lớn hơn mức này bị từ chối
SANDBOX_MAX_RESULT_BYTES = 256 * 1024  # result.json lớn hơn mức này bị từ chối

# =====================================================================
# G2 phiên 3 (REPLY ESC-G2-3)
# =====================================================================
# ---- Khởi chạy container qua Docker Engine API (phương án B, chỉ thư viện chuẩn). CHƯA KIỂM CHỨNG ----
DOCKER_SOCKET = os.environ.get("DOCKER_SOCKET", "/var/run/docker.sock")
SANDBOX_API_TIMEOUT_S = 30.0           # hạn cho mỗi yêu cầu API ngắn (create, start, kill, remove, inspect)
SANDBOX_LOG_MAX_SIZE = "1m"            # json-file max-size: chặn log của container phình trên đĩa máy chủ
SANDBOX_LOG_READ_LIMIT = 2 * 1024 * 1024  # đọc tối đa chừng này byte log khi lấy stdout/stderr

# ---- Đề xuất giá trị tài nguyên từ số đo (CHỈ LÀ ĐỀ XUẤT; dựa trên cảnh demo nhẹ, đo lại với 30 đề dev) ----
SUGGEST_MEM_FACTOR, SUGGEST_MIN_MEMORY_MB, SUGGEST_MEM_STEP_MB = 2.0, 1024, 256
SUGGEST_PIDS_FACTOR, SUGGEST_MIN_PIDS, SUGGEST_PIDS_STEP = 3.0, 128, 64
SUGGEST_TIMEOUT_FACTOR, SUGGEST_MIN_TIMEOUT_S, SUGGEST_TIMEOUT_STEP_S = 5.0, 120, 30
