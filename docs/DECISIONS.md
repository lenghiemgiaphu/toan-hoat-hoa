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
| ADR-011 | 2026-11-24 | Nghiệm thu G1 theo B→A: code trước, đánh dấu CHƯA KIỂM CHỨNG, chủ dự án chạy Docker gửi log; ghim Manim sau lần build thành công đầu tiên | Môi trường Worker không có Manim/Docker/mạng | Điều phối (chủ dự án xác nhận)|
| ADR-012 | 2026-11-24 | Font Be Vietnam Pro commit trong pipeline/fonts/ kèm OFL.txt | Build lặp lại được, không phụ thuộc mạng | Điều phối |
| ADR-013 | 2026-11-24 | Tên biến duy nhất MODAL_RUN_URL (URL đầy đủ endpoint /run); API_CONTRACT dùng {MODAL_RUN_URL} | Hết lệch tên | Điều phối |
| ADR-014 | 2026-11-25 | VnScene giữ API duration=/checkpoint(t)/at()/end_at(); checkpoint() không tham số chỉ kiểm bố cục; prompt CODEGEN G2 cập nhật theo | Worker-Pipeline đã dựng, tốt hơn bản sổ tay | Điều phối |
| ADR-015 | 2026-11-26 | Ghim Manim CE 0.22.1, edge-tts 7.3.1, Python 3.11 theo pipeline/requirements.txt | | Điều phối |
| ADR-016 | 2026-11-26 | render_scene nhận factory, Scene tạo bên trong tempconfig; TTS_WORDS_PER_SEC lấy theo đo thực | | Worker-Pipeline (báo cáo G1-4) |

Danh sách phụ thuộc đã duyệt, ví dụ: Next.js, Tailwind, shadcn/ui, Zod, vitest, Supabase JS, lucide-react.
