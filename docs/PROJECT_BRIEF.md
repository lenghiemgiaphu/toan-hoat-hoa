## 1. Tóm tắt dự án và các quyết định đã chốt

- **Sản phẩm:** Học sinh nhập đề toán bằng tiếng Việt → hệ thống sinh video hoạt họa kiểu 3Blue1Brown (Manim) có lời thuyết minh tiếng Việt → học sinh/thầy cô chấm điểm theo rubric.
- **Mục tiêu 1–2 tháng tới:** Website chạy thật, có đăng nhập, tạo job, xem tiến độ trực tiếp, xem video, chấm rubric; pipeline có tự sửa lỗi + thư viện cảnh + kiểm tra bố cục + kiểm tra thị giác + kiểm tra toán.

| Mã | Ngày | Quyết định | Lý do | Ai quyết |
|----|------|-----------|-------|----------|
| ADR-001 | 2026-11-24 | Manim Community Edition, ghim phiên bản | Không dùng manimgl (API khác) | Chủ dự án + Điều phối |
| ADR-002 | 2026-11-24 | Render worker chạy trên Modal (Starter) | Kiểm tra lại giá và hạn mức trên trang chính thức trước khi mở rộng | Chủ dự án + Điều phối |
| ADR-003 | 2026-11-24 | Supabase: Auth (Google + Email), Postgres, Realtime, Storage | RLS bật cho mọi bảng | Chủ dự án + Điều phối |
| ADR-004 | 2026-11-24 | Web: Next.js (App Router) + TypeScript + Tailwind + shadcn/ui trên Vercel; UI khởi tạo bằng v0 | — | Chủ dự án + Điều phối |
| ADR-005 | 2026-11-24 | LLM: Claude API; tên model đặt trong biến môi trường | Sonnet cho sinh code; thử Haiku cho tác vụ rẻ (Vision sơ loại, chuẩn hoá lời thoại) | Chủ dự án + Điều phối |
| ADR-006 | 2026-11-24 | TTS: edge-tts qua lớp `TTSProvider` có thể thay thế | edge-tts không chính thức, có thể hỏng | Chủ dự án + Điều phối |
| ADR-007 | 2026-11-24 | Giới hạn MVP: video 45–60 giây, 4–5 cảnh, 2 video/ngày/tài khoản, nháp 480p rồi cuối 720p | — | Chủ dự án + Điều phối |
| ADR-008 | 2026-11-24 | Mọi lần thử đều ghi vào bảng `attempts` | Phục vụ Giai đoạn 5 | Chủ dự án + Điều phối |
| ADR-009 | 2026-11-24 | Chữ tiếng Việt dùng `Text(font=...)`; `MathTex` chỉ chứa toán thuần | Giảm lỗi LaTeX | Chủ dự án + Điều phối |
| ADR-010 | 2026-11-24 | Giao diện tiếng Việt; chưa làm: đa ngôn ngữ, thanh toán, app mobile, upload ảnh đề | — | Chủ dự án + Điều phối |
| ADR-011 | 2026-11-24 | Nghiệm thu G1 theo B→A: code trước, đánh dấu CHƯA KIỂM CHỨNG, chủ dự án chạy Docker gửi log; ghim Manim sau lần build thành công đầu tiên | Môi trường Worker không có Manim/Docker/mạng | Điều phối (chủ dự án xác nhận)
| ADR-012 | 2026-11-24 | Font Be Vietnam Pro commit trong pipeline/fonts/ kèm OFL.txt | Build lặp lại được, không phụ thuộc mạng | Điều phối
| ADR-013 | 2026-11-24 | Tên biến duy nhất MODAL_RUN_URL (URL đầy đủ endpoint /run); API_CONTRACT dùng {MODAL_RUN_URL} | Hết lệch tên | Điều phối|
| ADR-014 | 2026-11-25 | VnScene giữ API duration=/checkpoint(t)/at()/end_at(); checkpoint() không tham số chỉ kiểm bố cục; prompt CODEGEN G2 cập nhật theo | Worker-Pipeline đã dựng, tốt hơn bản sổ tay | Điều phối |
| ADR-015 | Ghim Manim CE 0.22.1, edge-tts 7.3.1, Python 3.11 theo pipeline/requirements.txt | Điều phối |
| ADR-016 | render_scene nhận factory, Scene tạo bên trong tempconfig; TTS_WORDS_PER_SEC lấy theo đo thực | Worker-Pipeline (báo cáo G1-4) |


### 1.1 Cấu trúc repo (monorepo)

```text
toan-hoat-hoa/
  apps/web/                  # Next.js: UI từ v0 + tầng dữ liệu
    components/  app/        # UI (v0 sở hữu phần trình bày)
    lib/  hooks/  app/api/   # Tầng dữ liệu (Claude Code sở hữu)
    types/database.ts        # Sinh tự động từ Supabase
    types/ui.ts              # View-model cho UI
  pipeline/                  # Python: manim, tts, claude clients, lint, verifier
    scene_lib/  prompts/  tests/
  worker/                    # Modal app bọc pipeline
  supabase/migrations/       # SQL
  docs/                      # PROJECT_BRIEF, DECISIONS, API_CONTRACT, STATE
  eval/                      # Giai đoạn 5–6 (chưa làm)
```

### 1.2 Luồng pipeline

```text
Đề bài → [1] Planner: chọn cảnh từ thư viện + script JSON (có claims toán)
       → [2] Math Verifier (SymPy / số học)
       → [3] Chuẩn hoá lời thoại → TTS → đo độ dài audio từng cảnh
       → [4] Mỗi cảnh: sinh/điền code → AST check → render nháp 480p (sandbox)
              lỗi → phân loại → Repair (tối đa 3 vòng)
       → [5] Layout lint (bounding box) → Repair nếu vi phạm
       → [6] Vision QA (3 khung hình/cảnh) → Repair nếu có lỗi nặng
       → [7] Render 720p → ghép audio → nối cảnh → upload Storage
```

### 1.3 Trạng thái job (`status` enum, khoá cứng)

| `status` | `progress_pct` | Thông điệp tiếng Việt cho UI |
| :--- | :---: | :--- |
| `queued` | `0` | Đang xếp hàng |
| `scripting` | `10` | Đang soạn kịch bản |
| `verifying_math` | `20` | Đang kiểm tra phép toán |
| `synthesizing_audio` | `30` | Đang tạo giọng đọc |
| `rendering_draft` | `45` | Đang dựng bản nháp |
| `layout_check` | `60` | Đang kiểm tra bố cục |
| `vision_check` | `70` | Đang kiểm tra hình ảnh |
| `rendering_final` | `85` | Đang dựng bản chính thức |
| `completed` | `100` | Hoàn thành |
| `failed` | `—` | Không tạo được video (kèm lý do dễ hiểu) |

> [!IMPORTANT]
> Đổi enum này = cần **ESCALATION PACKET** (mục 2.3), vì ảnh hưởng DB, worker và UI cùng lúc.


### 3.5 Biến môi trường và ai giữ khoá

| Biến | Nơi đặt | Ghi chú |
| :--- | :--- | :--- |
| `NEXT_PUBLIC_SUPABASE_URL`,<br>`NEXT_PUBLIC_SUPABASE_ANON_KEY` | Vercel + local | Công khai được (RLS bảo vệ) |
| `SUPABASE_SERVICE_ROLE_KEY` | Modal secret + Vercel (chỉ server) | **Tuyệt đối không** đưa vào code client hay commit |
| `ANTHROPIC_API_KEY` | Modal secret | Chỉ worker; đặt giới hạn chi tiêu trong Anthropic Console |
| `CLAUDE_MODEL_CODEGEN`,<br>`CLAUDE_MODEL_VISION`,<br>`CLAUDE_MODEL_LIGHT` | Modal secret | Đổi model không cần sửa code |
| `WORKER_SHARED_TOKEN`,<br>`MODAL_RUN_URL` | Vercel (server) + Modal | Xác thực Next.js → Modal |
| `DAILY_BUDGET_USD` | Modal secret | Kill switch: tổng `cost_usd` trong ngày vượt ngưỡng thì từ chối job mới |
````[cite: 1]
