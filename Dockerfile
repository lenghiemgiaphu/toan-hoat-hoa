# syntax=docker/dockerfile:1
# Build (context = thư mục pipeline/):  docker build -t toan-pipeline pipeline/
FROM python:3.11-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LANG=C.UTF-8 LC_ALL=C.UTF-8


    # Bước 2a: Cài thư viện biên dịch, ffmpeg và cairo/pango
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential pkg-config python3-dev \
    ffmpeg fontconfig \
    libcairo2-dev libpango1.0-dev \
    && rm -rf /var/lib/apt/lists/*


# Bước 2b: Cài LaTeX và dvisvgm cho Manim
RUN apt-get update && apt-get install -y --no-install-recommends \
    texlive-latex-base \
    texlive-latex-recommended \
    texlive-fonts-recommended \
    texlive-science \
    texlive-xetex \
    dvisvgm \
    cm-super \
    preview-latex-style \
    && rm -rf /var/lib/apt/lists/*



# Bước 2c: dsfont.sty. Template LaTeX mặc định của Manim nạp gói này, nhưng gói Debian chứa nó
# (texlive-fonts-extra) cần thêm ~1,4 GB đĩa, làm Docker Desktop của chủ dự án sập khi giải nén.
# Dự án chỉ dùng toán thuần (MathTex), không dùng \mathds, nên tạo bản giả nhỏ: \mathds -> \mathbb.
# Hệ quả: nếu sau này cần đúng ký hiệu double-stroke (ví dụ chữ R rỗng kiểu dsfont) thì phải cài gói thật.
RUN mkdir -p /usr/local/share/texmf/tex/latex/dsfont \
 && printf '%s\n' \
      '\NeedsTeXFormat{LaTeX2e}' \
      '\ProvidesPackage{dsfont}[2024/01/01 stub: mathds falls back to mathbb]' \
      '\RequirePackage{amssymb}' \
      '\providecommand{\mathds}[1]{\mathbb{#1}}' \
      '\endinput' \
      > /usr/local/share/texmf/tex/latex/dsfont/dsfont.sty \
 && mktexlsr

# Font Be Vietnam Pro (ADR-012): chủ dự án đặt TTF + OFL.txt vào pipeline/fonts/
COPY fonts/ /usr/share/fonts/truetype/be-vietnam-pro/
RUN fc-cache -f \
 && fc-list : family | grep -qi "Be Vietnam Pro" \
 || { echo "LỖI: không thấy font 'Be Vietnam Pro'. Hãy đặt file .ttf vào pipeline/fonts/ (xem fonts/README.md)." >&2; exit 1; }

# Manim cần latex + dvisvgm trong PATH; kiểm tra sớm để build hỏng thì hỏng ngay.
RUN for b in latex xelatex dvisvgm ffmpeg ffprobe; do \
      command -v "$b" >/dev/null || { echo "LỖI: thiếu '$b' trong PATH" >&2; exit 1; }; \
    done

# Template LaTeX mặc định của Manim nạp các gói .sty dưới đây; thiếu gói nào thì MathTex hỏng.
# Kiểm tra sớm và liệt kê đủ những gói thiếu (kpsewhich trả rỗng nếu không thấy).
RUN missing=""; \
    for f in amsmath amssymb babel dsfont setspace tipa relsize textcomp mathrsfs calligra \
             wasysym ragged2e physics xcolor microtype; do \
      [ -n "$(kpsewhich "$f.sty")" ] || missing="$missing $f.sty"; \
    done; \
    [ -z "$missing" ] || { echo "LỖI: thiếu gói LaTeX:$missing" >&2; exit 1; }

WORKDIR /app
# requirements.tx[t] là mẹo để file này là tuỳ chọn (chưa có trước lần freeze đầu tiên)
COPY requirements.in requirements.tx[t] /tmp/req/
RUN if [ -f /tmp/req/requirements.txt ]; then \
      pip install -r /tmp/req/requirements.txt; \
    else \
      pip install -r /tmp/req/requirements.in; \
    fi

COPY . /app/pipeline/
CMD ["python", "-m", "pipeline.cli", "--help"]