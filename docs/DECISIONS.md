# DECISIONS.md

Nhật ký quyết định (ADR) của dự án Toán Hoạt Họa. Chỉ chủ dự án (hoặc Worker theo chỉ định trong Reply Packet) được sửa file này.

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
| ADR-011 | 2026-11-24 | Nghiệm thu G1 theo B→A: code trước, đánh dấu CHƯA KIỂM CHỨNG, chủ dự án chạy Docker gửi log; ghim Manim sau lần build thành công đầu tiên | Môi trường Worker không có Manim/Docker/mạng | Điều phối (chủ dự án xác nhận) |
| ADR-012 | 2026-11-24 | Font Be Vietnam Pro commit trong `pipeline/fonts/` kèm OFL.txt; Dockerfile chỉ COPY và chạy `fc-cache` | Build lặp lại được, không phụ thuộc mạng | Điều phối |
| ADR-013 | 2026-11-24 | Tên biến duy nhất `MODAL_RUN_URL` (URL đầy đủ của endpoint `/run`); API_CONTRACT dùng `{MODAL_RUN_URL}` | Hết lệch tên giữa API_CONTRACT và bảng biến môi trường | Điều phối |
| ADR-014 | 2026-11-25 | VnScene giữ API `duration=` / `checkpoint(t)` / `at()` / `end_at()`; thêm `checkpoint()` không tham số chỉ kiểm bố cục; prompt CODEGEN G2 cập nhật theo | Worker-Pipeline đã dựng, tốt hơn bản Sổ tay | Điều phối |
| ADR-015 | 2026-11-27 | Ghim Manim CE 0.22.1, edge-tts 7.3.1, Python 3.11 theo `pipeline/requirements.txt` | Build lặp lại được; bản ghim sinh bằng `pip freeze` sau khi 185 test đạt trong Docker | Điều phối |
| ADR-016 | 2026-11-27 | `render_scene` nhận factory, Scene tạo bên trong `tempconfig`; `TTS_WORDS_PER_SEC` lấy theo đo thực, tách theo giọng | Scene tạo ngoài `tempconfig` ra 1080p60 mặc định; tốc độ đọc thật thấp hơn ước lượng ban đầu | Worker-Pipeline (báo cáo G1-4), Điều phối xác nhận |
| ADR-017 | 2026-11-27 | Giới hạn từ cho PLANNER: tổng 140–165 từ `narration_spoken`, mỗi cảnh 25–45 từ. Tốc độ đọc thận trọng: Hoài My 3,0 và Nam Minh 3,2 từ/giây | Đo từ audio thật ở G1 (Hoài My 3,07–3,30; Nam Minh 3,33 nhưng mới 1 mẫu); chừa biên 4 giây dưới trần 60 giây. G2 phải ghi số từ và `audio_s` mỗi cảnh để hiệu chỉnh thêm | Điều phối |
| ADR-018 | 2026-11-27 | Thu gọn gói LaTeX thừa trong Dockerfile (`texlive-fonts-extra`, `texlive-science`) hoãn sang G4c; chỉ làm khi 30 đề dev vẫn render đủ | Manim 0.22.1 dùng template LaTeX tối giản, nhưng code do LLM sinh có thể cần gói khác; image lớn ảnh hưởng thời gian build và Modal | Điều phối |
| ADR-019 | 2026-11-27 | Job failed không tính vào 2 lượt/ngày. Trần cứng 5 job/24h (mọi trạng thái) để chặn lạm dụng chi phí. Trigger và `jobs_used_today()` dùng chung một định nghĩa. Thêm khóa advisory theo user. | Người dùng không mất lượt vì lỗi hệ thống. `DAILY_BUDGET_USD` là chốt chặn cuối. | Điều phối (chủ dự án ủy quyền) |
| ADR-020 | 2026-11-27 | Thay phần dưới của ADR-017: tổng lời thoại 150–165 từ (trước là 140–165). Mỗi cảnh vẫn 25–45 từ. Cổng cứng là tổng `audio_s` đo thật, phải nằm trong 45–60 s. | 140 từ ÷ 3,33 từ/s ≈ 42 s, thấp hơn mức 45 s của ADR-007. 150–165 từ cho 45,0–53,7 s ở cả hai giọng, theo tốc độ đo được. | Điều phối |
| ADR-021 | 2026-11-27 | Bảo mật Migration 001: (a) trigger `BEFORE INSERT` ép mọi cột ngoài prompt về mặc định khi không phải service role. (b) Bỏ `jobs_public_read`, `GET /api/jobs/[id]` dùng service role. (c) `evaluations` chỉ ghi qua API route bằng service role, `evaluator_role` lấy từ `profiles`, admin không chấm. (d) Khóa advisory ở trigger giới hạn ngày. | Chặn giả mạo trạng thái và chi phí, chặn lộ `manim_code` và `script_json`, chặn khai man vai trò làm sai dữ liệu G5. | Điều phối |
| ADR-022 | 2026-11-27 | Bucket videos công khai, đường dẫn `jobs/{job_id}/final.mp4` (UUID). Video của job `is_public=false` vẫn xem được nếu biết URL. Chấp nhận cho MVP; xem lại trước khi mở rộng. | Đơn giản, URL không đoán được | Chủ dự án |
| ADR-023 | 2026-11-27 | Bổ sung ADR-019: vượt trần 5 job/24h trả mã `TOO_MANY_ATTEMPTS` (HTTP 429), tách khỏi `DAILY_LIMIT_REACHED` (đủ 2 job không-failed). Admin chấm đánh giá bị từ chối với `EVALUATION_NOT_ALLOWED` (403). | Huy hiệu "còn lượt" không thể mâu thuẫn với lỗi nhận được | Điều phối |
| ADR-024 | 2026-11-27 | Mỗi lúc chỉ làm việc với một Worker. Thứ tự mặc định: G2 → G3 → G4a → G4b → G4c. Lịch 8 tuần ở Sổ tay mục 9 hết hiệu lực, Điều phối lập lại khi có số giờ thực. | Một chủ dự án, 10 giờ/tuần, mỗi Worker thêm một luồng chuyển tin và review | Chủ dự án |



## Danh sách phụ thuộc đã duyệt

- **Web (`apps/web`):** Next.js, React, TypeScript, Tailwind CSS, shadcn/ui, lucide-react, Zod, vitest, Supabase JS (gồm gói SSR cho Next.js).
- **Pipeline (Python):** các gói trong `pipeline/requirements.txt` (ADR-015): manim, edge-tts, sympy, numpy, pytest và các phụ thuộc gián tiếp đã ghim.
- Mọi phụ thuộc ngoài danh sách này cần **ESCALATION PACKET** trước khi thêm.
- jsonschema
