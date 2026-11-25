# syntax=docker/dockerfile:1
# Build (context = thư mục pipeline/):  docker build -t toan-pipeline pipeline/
FROM python:3.11-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LANG=C.UTF-8 LC_ALL=C.UTF-8

RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential pkg-config python3-dev \
      ffmpeg fontconfig \
      libcairo2-dev libpango1.0-dev \
      texlive-latex-base texlive-latex-recommended texlive-latex-extra \
      texlive-fonts-recommended texlive-xetex \
    && rm -rf /var/lib/apt/lists/*

# Font Be Vietnam Pro (ADR-012): chủ dự án đặt TTF + OFL.txt vào pipeline/fonts/
COPY fonts/ /usr/share/fonts/truetype/be-vietnam-pro/
RUN fc-cache -f \
 && fc-list : family | grep -qi "Be Vietnam Pro" \
 || { echo "LỖI: không thấy font 'Be Vietnam Pro'. Hãy đặt file .ttf vào pipeline/fonts/ (xem fonts/README.md)." >&2; exit 1; }

# Manim cần latex + dvisvgm trong PATH; kiểm tra sớm để build hỏng thì hỏng ngay.
RUN for b in latex xelatex dvisvgm ffmpeg ffprobe; do \
      command -v "$b" >/dev/null || { echo "LỖI: thiếu '$b' trong PATH" >&2; exit 1; }; \
    done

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
