"""
Kiểm thử cầu nối Arduino Cloud ↔ Render (offline: API Arduino được thay bằng bản giả).
Biến môi trường phải đặt TRƯỚC khi import cloud_server (ArduinoBridge đọc env lúc khởi tạo).
"""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("DEVICE_TOKEN", "token-test-123")
os.environ.setdefault("POSTURE_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

import arduino_cloud as ac  # noqa: E402
import cloud_server as cs  # noqa: E402

THING = "11111111-2222-3333-4444-555555555555"


def webhook_body(event="e1", ts="2026-10-24T05:00:01Z", score=40, dist=8.5, status="CUI_GAP", ir=1):
    return {"event_id": event, "webhook_id": "w", "device_id": "d", "thing_id": THING,
            "values": [
                {"id": "p-score", "name": "score", "value": score, "updated_at": ts},
                {"id": "p-dist", "name": "distance_cm", "value": dist, "updated_at": ts},
                {"id": "p-status", "name": "posture_status", "value": status, "updated_at": ts},
                {"id": "p-ir", "name": "ir_flags", "value": ir, "updated_at": ts},
                {"id": "p-cmd", "name": "cloud_cmd", "value": 0, "updated_at": "2026-01-01T00:00:00Z"},
            ]}


class FakeAPI:
    def __init__(self, props=None):
        self.published = []
        self.props = props or []

    def list_properties(self, thing_id):
        return self.props

    def publish(self, thing_id, pid, value):
        self.published.append((thing_id, pid, value))


class TestGiaiMa(unittest.TestCase):
    def test_bien_thanh_cam_bien(self):
        sensor, ids = ac.values_to_sensor(webhook_body()["values"])
        self.assertEqual(sensor, {"score": 40, "distance_cm": 8.5, "status": "CUI_GAP", "ir_left": 1, "ir_right": 0})
        self.assertEqual(ids["cloud_cmd"], "p-cmd")

    def test_dinh_dang_rest_api(self):
        sensor, _ = ac.values_to_sensor([{"id": "x", "name": "score", "last_value": 80},
                                         {"id": "y", "name": "ir_flags", "last_value": 3}])
        self.assertEqual(sensor, {"score": 80, "ir_left": 1, "ir_right": 1})

    def test_ma_hoa_lenh(self):
        v = ac.encode_cmd(7, manual=True, buzz=True, reset=False)
        self.assertEqual(v >> 3, 7)
        self.assertEqual(v & 7, ac.FLAG_MANUAL | ac.FLAG_BUZZ)

    def test_anh_xa_thing(self):
        self.assertEqual(ac.parse_thing_map(" a:phong-khach , b:phong-ngu,hong"), {"a": "phong-khach", "b": "phong-ngu"})


class TestCauNoi(unittest.TestCase):
    def setUp(self):
        self.got = []
        self.flags = {"phong-khach": (False, False, False)}
        self.acks = []
        self.b = ac.ArduinoBridge(lambda d, s: self.got.append((d, s)),
                                  lambda d: self.flags[d],
                                  lambda d, buzz, reset: self.acks.append((d, buzz, reset)),
                                  env={"ARDUINO_THINGS": f"{THING}:phong-khach"})

    def test_chong_trung_webhook(self):
        body = webhook_body()
        self.assertEqual(self.b.handle_values(THING, body["values"], "e1"), "phong-khach")
        self.assertIsNone(self.b.handle_values(THING, body["values"], "e1"), "cùng event_id → bỏ")
        self.assertIsNone(self.b.handle_values(THING, body["values"], "e2"), "cùng updated_at → bỏ")
        newer = webhook_body(event="e3", ts="2026-10-24T05:00:02Z", score=100)
        self.assertEqual(self.b.handle_values(THING, newer["values"], "e3"), "phong-khach")
        self.assertEqual(len(self.got), 2)

    def test_gui_lenh_chi_khi_can(self):
        self.b.api = FakeAPI()
        self.b.handle_values(THING, webhook_body()["values"], "e1")      # học property_id của cloud_cmd
        self.b.push_commands_once()                                     # lần đầu: đồng bộ chế độ
        self.b.push_commands_once()                                     # không đổi → không gửi
        self.assertEqual(len(self.b.api.published), 1)
        self.flags["phong-khach"] = (False, True, False)                # AI vừa cảnh báo → bíp
        self.b.push_commands_once()
        self.assertEqual(len(self.b.api.published), 2)
        _, pid, value = self.b.api.published[-1]
        self.assertEqual(pid, "p-cmd")
        self.assertTrue(value & ac.FLAG_BUZZ)
        self.assertEqual(self.acks[-1], ("phong-khach", True, False))
        seqs = [v >> 3 for _, _, v in self.b.api.published]
        self.assertEqual(seqs, sorted(set(seqs)), "số thứ tự luôn tăng")

    def test_tu_tim_property_id_qua_api(self):
        self.b.api = FakeAPI(props=[{"id": "p-cmd-api", "name": "cloud_cmd", "last_value": 0}])
        self.b.push_commands_once()
        self.assertEqual(self.b.api.published[0][1], "p-cmd-api")

    def test_khong_co_api_thi_khong_gui(self):
        self.b.push_commands_once()      # api = None
        self.assertEqual(self.acks, [])


class TestWebhookRender(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cs.arduino.thing_map = {THING: "phong-khach"}
        cls.c = TestClient(cs.app)

    def setUp(self):
        cs.arduino.seen_events.clear()
        cs.arduino.last_update.clear()
        with cs.lock:
            cs.devices.pop("phong-khach", None)

    def test_sai_token(self):
        self.assertEqual(self.c.post("/api/arduino/webhook?token=sai", json=webhook_body()).status_code, 401)
        self.assertEqual(self.c.post("/api/arduino/webhook", json=webhook_body()).status_code, 401)

    def test_webhook_cap_nhat_dung_may(self):
        r = self.c.post("/api/arduino/webhook?token=token-test-123", json=webhook_body())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["device_id"], "phong-khach")
        # PC Mini cùng mã máy nhận được dữ liệu cảm biến (để bật camera theo cảm biến)
        e = self.c.post("/api/edge/state", json={"stats": {}, "device": {"pin_hash": cs.pin_hash("phong-khach", "123456")}},
                        headers={"X-Device-Token": "token-test-123", "X-Device-Id": "phong-khach"}).json()
        self.assertEqual(e["sensor"]["score"], 40)
        # Trình duyệt đã đăng nhập máy đó thấy cảm biến "Arduino Cloud"
        web = TestClient(cs.app)
        web.post("/api/login", json={"machine": "phong-khach", "pin": "123456"})
        s = web.get("/api/stats").json()["sensor"]
        self.assertTrue(s["connected"])
        self.assertEqual(s["port"], "Arduino Cloud")
        self.assertEqual(s["status"], "CUI_GAP")
        self.assertEqual(s["ir_left"], 1)

    def test_du_lieu_arduino_song_lau_hon(self):
        self.c.post("/api/arduino/webhook?token=token-test-123", json=webhook_body())
        dev = cs.devices["phong-khach"]
        dev.sensor_seen -= 20                    # 20 giây không đổi giá trị: vẫn còn hiệu lực
        self.assertTrue(dev.sensor_fresh())
        dev.sensor_seen -= 15
        self.assertFalse(dev.sensor_fresh())

    def test_health_bao_trang_thai_arduino(self):
        h = self.c.get("/api/health").json()
        self.assertIn("arduino_cloud", h)
        self.assertNotIn("secret", str(h).lower())


if __name__ == "__main__":
    unittest.main()
