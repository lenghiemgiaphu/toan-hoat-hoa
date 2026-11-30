# STATE.md
- Giai đoạn hiện tại: G1 đã đóng (tag g1-done, commit 087c076). G2 đang dở: phiên 1 xong về mã, chưa có log pytest thật cho mã mới
- G0: xong (chủ dự án xác nhận 27/11)
- Đang làm: khôi phục môi trường Docker (image hỏng, build bị sập), commit công việc G2 (nhánh g2-phien1), bàn giao sang Điều phối mới
- ESC còn mở: (không). ESC-G2-1 và ESC-G2-2 đã trả lời (ADR-025 đến ADR-030)
- Worker: chỉ một Worker tại một thời điểm (ADR-024); hiện không có AI Terminal nên áp dụng ADR-011 và ADR-031 (chủ dự án chạy lệnh, gửi log đầy đủ)
- Tạm dừng: Worker-DB (G4a). Chờ G4a: chỗ lưu grade_level, mở rộng bảng attempts
- Commit mới nhất: 898defd (main và g2-phien1); công việc G2 chưa commit
- Cập nhật lần cuối: 2026-11-28


25/11/2026: G1 đã có code, chờ nghiệm thu bằng Docker.

25/11/2026: G1: code xong, build Docker lần 2 đang chạy (Dockerfile có dvisvgm + kiểm tra .sty

26/11/2026: G1 chờ G1-5; nợ kỹ thuật: Dockerfile thừa gói LaTeX (G4c), tách requirements-dev, render chưa đo trên Modal, test vượt khung chưa bắt chữ chồng chữ (G3 lint lo).

27/11/2026: G1 đã đóng; ESC-G2-1 đã trả lời; Worker-DB tạm dừng. Hai mục chờ G4a: chỗ lưu grade_level, mở rộng bảng attempts.

28/11/2026: build Docker đầy đủ bị sập (rpc EOF khi pip build ManimPango); image hiện tại hỏng (libxcb-shm.so.0 file too short), cần xóa và dựng lại. requirements.txt đã ghim thêm jsonschema (54 gói). Phiên 1 của G2 (patch g2_phien1) đã áp trên nhánh g2-phien1 nhưng chưa commit.
