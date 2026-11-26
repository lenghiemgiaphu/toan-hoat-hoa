"""Đăng ký marker để pytest không cảnh báo, kể cả khi chạy từ thư mục gốc repo (không thấy pytest.ini)."""


def pytest_configure(config):
    config.addinivalue_line("markers", "manim: cần Manim + LaTeX + font Be Vietnam Pro (chạy trong Docker)")
    config.addinivalue_line("markers", "network: cần mạng thật (edge-tts)")
