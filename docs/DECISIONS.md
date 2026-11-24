# DECISIONS.md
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

Danh sách phụ thuộc đã duyệt, ví dụ: Next.js, Tailwind, shadcn/ui, Zod, vitest, Supabase JS, lucide-react.
