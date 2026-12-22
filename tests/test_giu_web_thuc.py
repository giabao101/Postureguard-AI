"""keep_awake.py: web tự gọi chính nó mỗi 10 phút để Render gói Free không ngủ. Chạy OFFLINE (không mở mạng thật)."""

import os
import sys
import tempfile
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("DEVICE_TOKEN", "token-test-123")
os.environ.setdefault("POSTURE_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

import cloud_server as cs  # noqa: E402
import keep_awake as ka  # noqa: E402

RENDER = {"RENDER_EXTERNAL_URL": "https://vi-du.onrender.com"}


class FakeResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return b"{}"


class FakeStop:
    """Thay threading.Event: ghi lại thời gian chờ, dừng sau n vòng."""

    def __init__(self, rounds):
        self.waits, self.rounds = [], rounds

    def wait(self, sec):
        self.waits.append(sec)
        return len(self.waits) > self.rounds


class TestGiuWebThuc(unittest.TestCase):
    def tearDown(self):
        ka.stop()

    def test_chi_bat_tren_render(self):
        self.assertFalse(ka.start({}))
        self.assertFalse(ka.start({**RENDER, "KEEP_AWAKE_MIN": "0"}))
        self.assertTrue(ka.start(RENDER))
        self.assertEqual(ka.state["every_min"], 10)

    def test_dia_chi_goi(self):
        self.assertEqual(ka.target_url(RENDER), "https://vi-du.onrender.com/api/health")
        self.assertEqual(ka.target_url({**RENDER, "KEEP_AWAKE_URL": "https://khac.vn/"}), "https://khac.vn/api/health")
        self.assertEqual(ka.target_url({"KEEP_AWAKE_URL": "file:///etc/passwd"}), "")

    def test_luon_duoi_15_phut(self):
        for value, want in (("", 10), ("abc", 10), ("5", 5), ("60", 14), ("0.1", 1), ("-3", 0)):
            self.assertEqual(ka.every_minutes({"KEEP_AWAKE_MIN": value}), want, value)

    def test_goi_moi_10_phut_loi_thi_thu_lai_som(self):
        results = iter([FakeResponse(), urllib.error.URLError("mat mang"), FakeResponse()])
        seen = []

        def opener(req, timeout):
            seen.append(req.full_url)
            r = next(results)
            if isinstance(r, Exception):
                raise r
            return r

        stop = FakeStop(3)
        ka._loop("https://vi-du.onrender.com/api/health", 10, stop, opener)
        self.assertEqual(seen, ["https://vi-du.onrender.com/api/health"] * 3)
        self.assertEqual(stop.waits, [ka.FIRST_SEC, 600, ka.RETRY_SEC, 600])
        self.assertIsNotNone(ka.state["last_ok"])

    def test_health_bao_trang_thai_nhung_khong_lo_dia_chi(self):
        d = TestClient(cs.app).get("/api/health").json()
        self.assertEqual(d["status"], "ok")
        self.assertEqual(set(d["keep_awake"]), {"on", "every_min", "last_ok"})

    def test_khong_hien_tren_giao_dien(self):
        from dashboard_html import DASHBOARD_HTML, LOGIN_HTML
        for html in (DASHBOARD_HTML, LOGIN_HTML):
            self.assertNotIn("keep_awake", html)


if __name__ == "__main__":
    unittest.main()
