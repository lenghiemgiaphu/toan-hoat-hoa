# Font Be Vietnam Pro (ADR-012)

Chủ dự án đặt vào thư mục này:
- các file `BeVietnamPro-*.ttf` (tối thiểu Regular và Bold),
- `OFL.txt` (giấy phép SIL OFL).

Dockerfile chỉ COPY thư mục này vào `/usr/share/fonts/...` rồi chạy `fc-cache`.
Thiếu font thì bước build báo lỗi rõ ràng.
