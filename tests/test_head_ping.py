"""Dịch vụ ping giữ Render khỏi ngủ (UptimeRobot…) mặc định gửi HEAD: trước đây mọi trang trả 405
nên bị báo "lỗi". Giờ HEAD trả cùng mã như GET, không có thân. Chạy OFFLINE."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DEVICE_TOKEN", "token-test-123")
os.environ.setdefault("POSTURE_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

import cloud_server as cs  # noqa: E402


class TestHeadPing(unittest.TestCase):
    def setUp(self):
        self.c = TestClient(cs.app)

    def test_head_health_200_khong_than(self):
        r = self.c.head("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, b"")
        self.assertEqual(self.c.get("/api/health").json()["status"], "ok")

    def test_head_cac_trang_giong_get(self):
        for path in ("/", "/login", "/static/js/wake.js"):
            g = self.c.get(path, follow_redirects=False)
            h = self.c.head(path, follow_redirects=False)
            self.assertEqual(h.status_code, g.status_code, path)
            self.assertNotEqual(h.status_code, 405, path)
            self.assertEqual(h.content, b"", path)

    def test_head_trang_khong_ton_tai_van_404(self):
        self.assertEqual(self.c.head("/khong-co-trang-nay").status_code, 404)

    def test_post_khong_doi(self):
        self.assertEqual(self.c.post("/api/health").status_code, 405)


if __name__ == "__main__":
    unittest.main()
