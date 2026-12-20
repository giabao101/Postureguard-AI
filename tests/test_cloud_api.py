"""
Kiểm thử cloud_server.py: token thiết bị, NHIỀU MÁY + ĐĂNG NHẬP bằng tài khoản (đã bỏ PIN),
tách biệt giữa các máy, chống dò mật khẩu, luồng lệnh web → PC Mini, cảm biến ESP32.
Không cần mạng, không cần Groq.
"""

import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["DEVICE_TOKEN"] = "token-test-123"
os.environ["POSTURE_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

from fastapi.testclient import TestClient  # noqa: E402

import cloud_server as cs  # noqa: E402
from tests_helpers_account import PW, account_for, login  # noqa: E402


def dev_headers(did):
    return {"X-Device-Token": "token-test-123", "X-Device-Id": did}


def push(c, did, ip="192.168.1.20", host="DESKTOP-PG", **stats):
    body = {"stats": {"total_alerts": 0, **stats}, "device": {"hostname": host, "lan_ip": ip}}
    return c.post("/api/edge/state", json=body, headers=dev_headers(did))


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app_client = TestClient(cs.app)
        cls.app_client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.app_client.__exit__(None, None, None)

    def setUp(self):
        with cs.lock:
            cs.devices.clear()
        cs._fails_ip.clear()
        cs._fails_dev.clear()
        self.c = TestClient(cs.app)          # mỗi test một "trình duyệt" (cookie riêng)

    def login(self, client, did, password=PW):
        return login(client, did, password)


class TestDangNhap(Base):
    def test_chua_dang_nhap_bi_chan(self):
        # Trang chủ giờ TỰ NHẬN MÁY (xem test_auto_device.py); API vẫn chặn khi chưa có cookie
        self.assertEqual(self.c.get("/login").status_code, 200)
        for path in ("/api/stats", "/api/current_frame", "/api/settings", "/api/wearable", "/api/me"):
            self.assertEqual(self.c.get(path).status_code, 401, path)
        for path in ("/api/camera/on", "/api/calibrate", "/api/chat"):
            self.assertEqual(self.c.post(path, json={}).status_code, 401, path)
        self.assertEqual(self.c.get("/api/health").status_code, 200, "health luôn công khai")

    def test_dang_nhap_tai_khoan_vao_dung_may(self):
        push(self.app_client, "phong-khach")
        r = self.login(self.c, "phong-khach")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.c.get("/api/me").json()["id"], "phong-khach")
        self.assertEqual(self.c.get("/").status_code, 200)

    def test_sai_mat_khau_va_tai_khoan_khong_ton_tai(self):
        push(self.app_client, "phong-khach")
        r = self.login(self.c, "phong-khach", "sai-mat-khau")
        self.assertEqual(r.status_code, 401)
        self.assertIn("Sai tên đăng nhập hoặc mật khẩu", r.json()["error"])
        r = self.c.post("/api/account/login", json={"username": "khong-co-ai", "password": PW})
        self.assertEqual(r.status_code, 401)
        self.assertNotIn("khong-co-ai", cs.devices)

    def test_da_bo_dang_nhap_bang_pin(self):
        push(self.app_client, "phong-khach")
        for body in ({"machine": "phong-khach", "pin": "123456"}, {"machine": "192.168.1.20", "pin": "1", "create": True}):
            self.assertEqual(self.c.post("/api/login", json=body).status_code, 404)
        self.assertEqual(self.c.get("/api/me").status_code, 401)

    def test_pc_mini_bao_bam_pin_cu_khong_mo_duoc_may(self):
        """edge_client bản cũ còn gửi pin_hash → server bỏ qua, máy vẫn chỉ vào được bằng tài khoản."""
        body = {"stats": {"total_alerts": 0}, "device": {"hostname": "PC", "pin_hash": "ab" * 32}}
        r = self.app_client.post("/api/edge/state", json=body, headers=dev_headers("phong-cu"))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["account"])
        self.assertFalse(cs.devices["phong-cu"].secured)
        self.assertIsNone(cs.devices["phong-cu"].effective_pin_hash)

    def test_dang_nhap_khi_pc_mini_chua_ket_noi(self):
        r = self.login(self.c, "may-co-dinh")
        self.assertEqual(r.status_code, 200, "đăng nhập được dù PC Mini chưa từng kết nối")
        self.assertFalse(self.c.get("/api/stats").json()["edge_online"])

    def test_chong_do_mat_khau(self):
        push(self.app_client, "phong-khach")
        for _ in range(cs.MAX_FAIL_PER_IP):
            self.login(self.c, "phong-khach", "sai-mat-khau")
        r = self.login(self.c, "phong-khach")
        self.assertEqual(r.status_code, 429, "đúng mật khẩu cũng bị chặn khi đang khoá")

    def test_cookie_gia_bi_tu_choi(self):
        push(self.app_client, "phong-khach")
        self.c.cookies.set(cs.COOKIE, f"phong-khach|{int(time.time()) + 999}|{'0' * 64}")
        self.assertEqual(self.c.get("/api/stats").status_code, 401)

    def test_doi_mat_khau_thi_phien_cu_het_han(self):
        push(self.app_client, "phong-doi-mk")
        self.login(self.c, "phong-doi-mk")
        self.assertEqual(self.c.get("/api/stats").status_code, 200)
        other = TestClient(cs.app)
        self.login(other, "phong-doi-mk")
        r = other.post("/api/account/password", json={"old": PW, "new": PW + "-moi"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.c.get("/api/stats").status_code, 401)
        self.assertEqual(other.get("/api/stats").status_code, 200, "máy vừa đổi vẫn giữ đăng nhập")

    def test_dang_xuat(self):
        push(self.app_client, "phong-khach")
        self.login(self.c, "phong-khach")
        self.c.post("/api/logout")
        self.assertEqual(self.c.get("/api/stats").status_code, 401)


class TestTachMay(Base):
    def test_bat_cam_chi_den_dung_may(self):
        push(self.app_client, "may-a", ip="192.168.1.11")
        push(self.app_client, "may-b", ip="192.168.1.12")
        a, b = TestClient(cs.app), TestClient(cs.app)
        self.login(a, "may-a")
        self.login(b, "may-b")
        a.post("/api/camera/on")
        a.post("/api/timer/start", json={"minutes": 5})
        self.assertTrue(a.get("/api/stats").json()["camera_active"], "bật camera trình duyệt của máy A")
        self.assertFalse(b.get("/api/stats").json()["camera_active"], "máy B không bị bật theo")
        self.assertTrue(a.get("/api/stats").json()["timer_active"])
        self.assertFalse(b.get("/api/stats").json()["timer_active"])

    def test_video_va_cam_bien_tach_rieng(self):
        push(self.app_client, "may-a")
        push(self.app_client, "may-b")
        jpeg = b"\xff\xd8" + b"A" * 50
        self.app_client.post("/api/edge/frame", content=jpeg, headers=dev_headers("may-a"))
        self.app_client.post("/api/sensor", json={"status": "CUI_GAP", "score": 30, "distance_cm": 8},
                             headers=dev_headers("may-a"))
        a, b = TestClient(cs.app), TestClient(cs.app)
        self.login(a, "may-a")
        self.login(b, "may-b")
        self.assertEqual(a.get("/api/current_frame").content, jpeg)
        self.assertEqual(b.get("/api/current_frame").content, cs.STANDBY_JPEG)
        self.assertEqual(a.get("/api/stats").json()["sensor"]["score"], 30)
        self.assertFalse(b.get("/api/stats").json()["sensor"]["connected"])
        self.assertEqual(a.get("/api/stats").json()["device"]["id"], "may-a")


class TestThietBi(Base):
    def test_token(self):
        self.assertEqual(self.c.post("/api/edge/state", json={"stats": {}}).status_code, 401)
        self.assertEqual(self.c.post("/api/sensor", json={}, headers={"X-Device-Token": "sai"}).status_code, 401)
        self.assertEqual(self.c.post("/api/edge/frame", content=b"\xff\xd8x").status_code, 401)

    def test_lenh_web_den_pc_mini(self):
        push(self.app_client, "phong-khach")
        self.login(self.c, "phong-khach")
        self.c.post("/api/camera/on")
        self.c.post("/api/settings", json={"head_tilt": 20, "voice_enabled": False})
        self.c.post("/api/calibrate")
        cmds = [c["cmd"] for c in push(self.app_client, "phong-khach").json()["commands"]]
        self.assertEqual(cmds, ["settings", "calibrate"], "bật cam giờ là camera trình duyệt, không gửi PC Mini")
        self.assertTrue(self.c.get("/api/stats").json()["camera_active"])
        self.assertEqual(cs.devices["phong-khach"].engine.settings["head_tilt"], 20.0)
        self.assertEqual(push(self.app_client, "phong-khach").json()["commands"], [], "lệnh chỉ giao một lần")

    def test_pc_mini_tat_van_vao_duoc(self):
        push(self.app_client, "phong-khach")
        self.login(self.c, "phong-khach")
        with cs.lock:
            cs.devices["phong-khach"].last_seen = 0
        s = self.c.get("/api/stats").json()
        self.assertFalse(s["edge_online"])
        self.assertFalse(s["camera_active"])
        self.assertEqual(self.c.get("/api/current_frame").content, cs.STANDBY_JPEG)
        for k in ("last_metrics", "sensor", "settings", "timer_active", "manual_mode", "total_alerts"):
            self.assertIn(k, s)

    def test_esp32_bip_khi_ai_canh_bao(self):
        push(self.app_client, "phong-khach")
        h = dev_headers("phong-khach")
        self.assertFalse(self.app_client.post("/api/sensor", json={"score": 40}, headers=h).json()["buzz"])
        e = push(self.app_client, "phong-khach").json()
        self.assertEqual(e["sensor"]["score"], 40)
        push(self.app_client, "phong-khach", total_alerts=1)
        self.assertTrue(self.app_client.post("/api/sensor", json={"score": 40}, headers=h).json()["buzz"])
        self.assertFalse(self.app_client.post("/api/sensor", json={"score": 40}, headers=h).json()["buzz"])

    def test_khung_hinh_204_khi_khong_doi(self):
        push(self.app_client, "phong-khach")
        self.login(self.c, "phong-khach")
        r = self.c.get("/api/current_frame")
        fid = r.headers["X-Frame-Id"]
        self.assertEqual(self.c.get(f"/api/current_frame?since={fid}").status_code, 204)

    def test_het_gio_gui_lenh_cho_dung_may(self):
        from datetime import datetime, timedelta
        push(self.app_client, "phong-khach")
        with cs.lock:
            cs.devices["phong-khach"].timer = datetime.now() - timedelta(seconds=1)
        time.sleep(1.5)
        cmds = [c["cmd"] for c in push(self.app_client, "phong-khach").json()["commands"]]
        self.assertIn("timer_expired", cmds)

    def test_khong_con_pin(self):
        with open(os.path.join(ROOT, "edge_client.py"), encoding="utf-8") as f:
            src = f.read()
        for gone in ("DEVICE_PIN", "pin_hash"):
            self.assertNotIn(gone, src)
        for gone in ("pin_hash", "find_device", "_load_fixed_pins", "_links"):
            self.assertFalse(hasattr(cs, gone), gone)
        self.assertEqual(cs.norm_id("Phong Khach"), "phong-khach")

    def test_khong_import_thu_vien_nang(self):
        for mod in ("cv2", "ultralytics", "torch", "serial"):
            self.assertNotIn(mod, vars(cs))


if __name__ == "__main__":
    unittest.main()
