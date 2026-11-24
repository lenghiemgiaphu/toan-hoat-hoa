### 3.4 API contract (bản đầu)

| Endpoint | Quyền | Mô tả |
| :--- | :--- | :--- |
| `POST /api/jobs` body `{prompt}` | Đăng nhập | Tạo job; trả `{job_id}`; lỗi `DAILY_LIMIT_REACHED` → HTTP 429 |
| `GET /api/jobs/[id]` | Chủ job hoặc job công khai | Trả `JobView` |
| `POST /api/jobs/[id]/share` | Chủ job | Bật/tắt `is_public` (dùng service role sau khi kiểm tra chủ sở hữu) |
| `POST /api/jobs/[id]/evaluations` | Đăng nhập | Gửi 3 điểm 1–5 và nhận xét; mỗi người một lần mỗi job |
| `POST [MODAL_URL]/run` body `{job_id}` | Header `x-worker-token` | Chỉ Next.js gọi; không bao giờ gọi từ trình duyệt |

Mã lỗi công khai thống nhất: `DAILY_LIMIT_REACHED`, `INVALID_PROMPT`, `JOB_NOT_FOUND`, `GENERATION_FAILED`, `BUDGET_EXCEEDED`. Thông báo cho người dùng luôn bằng tiếng Việt, không lộ stack trace.
````[cite: 2]
