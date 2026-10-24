"""
Kiểm thử cloud_server.py: token thiết bị, luồng lệnh web → PC Mini, cảm biến ESP32,
trạng thái khi PC Mini tắt, tương thích JSON cũ. Không cần mạng, không cần Groq.
"""

import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DEVICE_TOKEN"] = "token-test-123"
os.environ["POSTURE_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

from fastapi.testclient import TestClient  # noqa: E402

import cloud_server as cs  # noqa: E402

H = {"X-Device-Token": "token-test-123"}


class TestCloud(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = TestClient(cs.app)
        cls.c.__enter__()          # chạy startup (init DB, luồng hẹn giờ)

    @classmethod
    def tearDownClass(cls):
        cls.c.__exit__(None, None, None)

    def setUp(self):
        cs.edge.update(stats=None, last_seen=0.0)
        cs.sensor.update(data=None, last_seen=0.0, source=None)
        cs.commands.clear()

    def test_trang_chu_va_static(self):
        self.assertEqual(self.c.get("/").status_code, 200)
        self.assertEqual(self.c.get("/static/js/wake.js").status_code, 200)

    def test_pc_mini_tat_van_chay(self):
        s = self.c.get("/api/stats").json()
        self.assertFalse(s["edge_online"])
        self.assertFalse(s["camera_active"])
        self.assertEqual(s["last_status"], "WAITING")
        for k in ("last_metrics", "sensor", "settings", "timer_active", "manual_mode", "total_alerts"):
            self.assertIn(k, s)
        r = self.c.get("/api/current_frame")
        self.assertEqual(r.content, cs.STANDBY_JPEG)
        h = self.c.get("/api/health").json()
        self.assertEqual(h["status"], "ok")
        self.assertFalse(h["edge_online"])

    def test_token(self):
        self.assertEqual(self.c.post("/api/edge/state", json={"stats": {}}).status_code, 401)
        self.assertEqual(self.c.post("/api/sensor", json={}, headers={"X-Device-Token": "sai"}).status_code, 401)
        self.assertEqual(self.c.post("/api/edge/frame", content=b"\xff\xd8x").status_code, 401)

    def test_lenh_web_den_pc_mini(self):
        self.c.post("/api/camera/on")
        self.c.post("/api/settings", json={"head_tilt": 20, "voice_enabled": False})
        self.c.post("/api/calibrate")
        r = self.c.post("/api/edge/state", json={"stats": {"camera_active": True, "manual_mode": True,
                                                            "last_status": "GOOD_POSTURE", "total_alerts": 0,
                                                            "last_metrics": {"posture_score": 90},
                                                            "settings": {"head_tilt": 20.0}}}, headers=H).json()
        cmds = [c["cmd"] for c in r["commands"]]
        self.assertEqual(cmds, ["camera_on", "settings", "calibrate"])
        self.assertIn("settings", cmds)
        self.assertIn("calibrate", cmds)
        again = self.c.post("/api/edge/state", json={"stats": {}}, headers=H).json()
        self.assertEqual(again["commands"], [], "lệnh chỉ giao một lần")
        s = self.c.get("/api/stats").json()
        self.assertTrue(s["edge_online"])

    def test_cam_bien_esp32_va_bip(self):
        r = self.c.post("/api/sensor", json={"status": "NGHIENG_TRAI", "score": 40, "distance_cm": 22,
                                             "ir_left": 1, "ir_right": 0}, headers=H).json()
        self.assertEqual(r["mode"], "auto")
        self.assertFalse(r["buzz"])
        s = self.c.get("/api/stats").json()["sensor"]
        self.assertTrue(s["connected"])
        self.assertEqual(s["port"], "ESP32-WiFi")
        self.assertEqual(s["score"], 40)
        # PC Mini nhận dữ liệu cảm biến để FSM bật camera
        e = self.c.post("/api/edge/state", json={"stats": {"total_alerts": 0}}, headers=H).json()
        self.assertEqual(e["sensor"]["score"], 40)
        # PC Mini báo có cảnh báo mới → ESP32 bíp đúng một lần
        self.c.post("/api/edge/state", json={"stats": {"total_alerts": 1},
                                             "alerts": [{"types": ["HUNCHED_BACK"], "reason": "gù", "score": 50}]},
                    headers=H)
        self.assertTrue(self.c.post("/api/sensor", json={"score": 40}, headers=H).json()["buzz"])
        self.assertFalse(self.c.post("/api/sensor", json={"score": 40}, headers=H).json()["buzz"])

    def test_video_tu_pc_mini(self):
        self.c.post("/api/edge/state", json={"stats": {}}, headers=H)
        jpeg = b"\xff\xd8" + b"0" * 100
        self.assertEqual(self.c.post("/api/edge/frame", content=jpeg, headers=H).status_code, 200)
        self.assertEqual(self.c.get("/api/current_frame").content, jpeg)
        self.assertEqual(self.c.post("/api/edge/frame", content=b"khong phai jpeg", headers=H).status_code, 400)

    def test_hen_gio_tren_cloud(self):
        r = self.c.post("/api/timer/start", json={"hours": 0, "minutes": 1}).json()
        self.assertTrue(r["success"])
        s = self.c.get("/api/stats").json()
        self.assertTrue(s["timer_active"])
        self.assertGreater(s["timer_remaining"], 50)
        self.c.post("/api/timer/stop")
        self.assertFalse(self.c.get("/api/stats").json()["timer_active"])

    def test_het_gio_gui_lenh_cho_pc_mini(self):
        from datetime import datetime, timedelta
        with cs.lock:
            cs.timer["target"] = datetime.now() - timedelta(seconds=1)
        time.sleep(1.5)
        cmds = [c["cmd"] for c in self.c.post("/api/edge/state", json={"stats": {}}, headers=H).json()["commands"]]
        self.assertIn("timer_expired", cmds)

    def test_khong_import_thu_vien_nang(self):
        for mod in ("cv2", "ultralytics", "torch", "serial"):
            self.assertNotIn(mod, sys.modules.get("cloud_server").__dict__)


if __name__ == "__main__":
    unittest.main()
