### 3.4 API contract (bản đầu)

| Endpoint | Quyền | Mô tả |
| :--- | :--- | :--- |
| `POST /api/jobs` body `{prompt}` | Đăng nhập | Tạo job; trả `{job_id}`; lỗi `DAILY_LIMIT_REACHED` (đã có 2 job không failed trong 24h) hoặc `TOO_MANY_ATTEMPTS` (đã có 5 job mọi trạng thái trong 24h) → HTTP 429 |
| `GET /api/jobs/[id]` | Chủ job hoặc job công khai | Trả `JobView`. Khi planner từ chối đề: `status = failed`, `error_code = INVALID_PROMPT`, `errorPublic` là lời giải thích tiếng Việt (hiển thị dạng văn bản thuần) |
| `POST /api/jobs/[id]/share` | Chủ job | Bật/tắt `is_public` (dùng service role sau khi kiểm tra chủ sở hữu) |
| `POST /api/jobs/[id]/evaluations` | Đăng nhập | Gửi 3 điểm 1–5 và nhận xét; mỗi người một lần mỗi job. Admin không được chấm (`EVALUATION_NOT_ALLOWED`, HTTP 403) |
| `POST {MODAL_RUN_URL}` body `{job_id}` | Header `x-worker-token` | Chỉ Next.js gọi; không bao giờ gọi từ trình duyệt |

Mã lỗi công khai thống nhất: `DAILY_LIMIT_REACHED`, `TOO_MANY_ATTEMPTS`, `EVALUATION_NOT_ALLOWED`, `INVALID_PROMPT`, `JOB_NOT_FOUND`, `GENERATION_FAILED`, `BUDGET_EXCEEDED`. Thông báo cho người dùng luôn bằng tiếng Việt, không lộ stack trace.
