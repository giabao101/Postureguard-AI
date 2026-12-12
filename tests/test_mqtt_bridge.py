"""
Kiểm thử ESP32 gửi qua MQTT (mqtt_bridge.py + cloud_server._mqtt_sensor). Offline: không nối broker thật.
"""

import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DEVICE_TOKEN", "token-test-123")
os.environ.setdefault("POSTURE_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))

import mqtt_bridge as mb  # noqa: E402

TOKEN = "token-test-123"


def msg(**data) -> bytes:
    return json.dumps(data).encode()


class TestSensorRouter(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.reply = {"mode": "auto", "buzz": False, "reset": False}
        self.router = mb.SensorRouter(TOKEN, self._handler, log=lambda *_: None)

    def _handler(self, did, data):
        self.calls.append((did, data))
        return dict(self.reply)

    def test_dung_token_goi_handler_va_bo_token(self):
        out = self.router.route("postureguard/pg-demo/sensor",
                                msg(token=TOKEN, status="CUI_GAP", score=30, distance_cm=8.2, ir_left=0,
                                    ir_right=0, buzzer=1, la="bo qua"))
        self.assertEqual(self.calls, [("pg-demo", {"status": "CUI_GAP", "score": 30, "distance_cm": 8.2,
                                                   "ir_left": 0, "ir_right": 0, "buzzer": 1})])
        self.assertEqual(out, [("postureguard/pg-demo/mode", "auto", True)])

    def test_sai_hoac_thieu_token_bi_bo_qua(self):
        self.assertEqual(self.router.route("postureguard/x/sensor", msg(token="sai", score=30)), [])
        self.assertEqual(self.router.route("postureguard/x/sensor", msg(score=30)), [])
        self.assertEqual(self.calls, [])

    def test_server_chua_dat_token_thi_tu_choi_het(self):
        r = mb.SensorRouter("", self._handler, log=lambda *_: None)
        self.assertEqual(r.route("postureguard/x/sensor", msg(token="", score=30)), [])
        self.assertEqual(self.calls, [])

    def test_payload_rac_va_chu_de_la(self):
        self.assertEqual(self.router.route("postureguard/x/sensor", b"khong-phai-json"), [])
        self.assertEqual(self.router.route("postureguard/x/sensor", b"[1,2]"), [])
        self.assertEqual(self.router.route("postureguard/x/sensor", b"x" * 2000), [])
        self.assertEqual(self.router.route("khac/x/sensor", msg(token=TOKEN)), [])
        self.assertEqual(self.router.route("postureguard/x/y/sensor", msg(token=TOKEN)), [])
        self.assertEqual(self.calls, [])

    def test_che_do_chi_gui_khi_doi_va_lenh_bip(self):
        t = "postureguard/d1/sensor"
        self.assertEqual(self.router.route(t, msg(token=TOKEN, score=100)), [("postureguard/d1/mode", "auto", True)])
        self.assertEqual(self.router.route(t, msg(token=TOKEN, score=100)), [], "chế độ không đổi → không gửi lại")
        self.reply = {"mode": "manual", "buzz": True, "reset": True}
        out = self.router.route(t, msg(token=TOKEN, score=40))
        self.assertIn(("postureguard/d1/mode", "manual", True), out)
        cmd = [p for (topic, p, retain) in out if topic.endswith("/cmd")]
        self.assertEqual(json.loads(cmd[0]), {"buzz": True, "reset": True})
        self.assertFalse([r for (topic, _, r) in out if topic.endswith("/cmd")][0], "lệnh bíp không được retain")
        self.router.forget()
        self.reply = {"mode": "manual"}
        self.assertEqual(self.router.route(t, msg(token=TOKEN, score=100)),
                         [("postureguard/d1/mode", "manual", True)], "nối lại broker → gửi lại chế độ")

    def test_prefix_tuy_chinh(self):
        r = mb.SensorRouter(TOKEN, self._handler, prefix="nha-em", log=lambda *_: None)
        self.assertEqual(r.subscribe_topic, "nha-em/+/sensor")
        self.assertTrue(r.route("nha-em/a/sensor", msg(token=TOKEN, score=100)))
        self.assertEqual(r.route("postureguard/a/sensor", msg(token=TOKEN, score=100)), [])


class TestConfig(unittest.TestCase):
    def test_khong_co_host_thi_khong_chay(self):
        self.assertIsNone(mb.start_bridge(TOKEN, lambda *_: {}, log=lambda *_: None, env={}))

    def test_doc_bien_moi_truong(self):
        cfg = mb.config_from_env({"MQTT_HOST": " broker.vd ", "MQTT_PORT": "1883", "MQTT_USER": "u",
                                  "MQTT_PASS": "p", "MQTT_TLS": "0", "MQTT_TOPIC_PREFIX": "/pg/"})
        self.assertEqual(cfg, {"host": "broker.vd", "port": 1883, "user": "u", "password": "p",
                               "tls": False, "prefix": "pg"})
        self.assertEqual(mb.config_from_env({})["port"], 8883)
        self.assertTrue(mb.config_from_env({})["tls"])


class FakeClient:
    def __init__(self):
        self.published, self.subscribed = [], []

    def publish(self, topic, payload, qos=0, retain=False):
        self.published.append((topic, payload, retain))

    def subscribe(self, topic, qos=0):
        self.subscribed.append(topic)


class FakeMsg:
    def __init__(self, topic, payload):
        self.topic, self.payload = topic, payload


class TestMqttBridgeCallbacks(unittest.TestCase):
    def setUp(self):
        self.router = mb.SensorRouter(TOKEN, lambda did, d: {"mode": "auto", "buzz": True},
                                      log=lambda *_: None)
        self.bridge = mb.MqttBridge({"host": "x"}, self.router, log=lambda *_: None)
        self.client = FakeClient()

    def test_noi_xong_thi_nghe_chu_de_sensor(self):
        class RC:
            is_failure = False
        self.bridge._on_connect(self.client, None, None, RC())
        self.assertTrue(self.bridge.connected)
        self.assertEqual(self.client.subscribed, ["postureguard/+/sensor"])

    def test_broker_tu_choi(self):
        class RC:
            is_failure = True
        self.bridge._on_connect(self.client, None, None, RC())
        self.assertFalse(self.bridge.connected)
        self.assertEqual(self.client.subscribed, [])

    def test_nhan_tin_thi_gui_lai_lenh(self):
        self.bridge._on_message(self.client, None, FakeMsg("postureguard/d/sensor", msg(token=TOKEN, score=30)))
        topics = [t for t, _, _ in self.client.published]
        self.assertEqual(topics, ["postureguard/d/mode", "postureguard/d/cmd"])

    def test_khoi_dong_paho_that_khong_ra_mang(self):
        """Tạo client paho thật (API v2) nối tới cổng đóng trên máy này — không gọi broker ngoài."""
        cfg = mb.config_from_env({"MQTT_HOST": "127.0.0.1", "MQTT_PORT": "1", "MQTT_TLS": "0"})
        bridge = mb.MqttBridge(cfg, self.router, log=lambda *_: None)
        try:
            self.assertTrue(bridge.start())
            self.assertIsNotNone(bridge.client)
        finally:
            bridge.stop()


class TestCloudServerMqtt(unittest.TestCase):
    """MQTT đi CÙNG đường với POST /api/sensor: lưu số liệu, FSM, lệnh bíp một lần."""

    @classmethod
    def setUpClass(cls):
        import cloud_server as cs
        cls.cs = cs

    def test_mqtt_luu_so_lieu_va_tra_lenh_bip_mot_lan(self):
        cs = self.cs
        dev = cs.get_device("mqtt-test")
        reply = cs._mqtt_sensor("mqtt-test", {"status": "CUI_GAP", "score": 30, "distance_cm": 8})
        self.assertEqual(set(reply), {"mode", "buzz", "reset"})
        self.assertEqual(dev.sensor["status"], "CUI_GAP")
        self.assertEqual(dev.sensor_source, "ESP32-MQTT")
        self.assertTrue(dev.sensor_fresh())
        with cs.lock:
            dev.buzz_pending = True
        self.assertTrue(cs._mqtt_sensor("mqtt-test", {"score": 100})["buzz"])
        self.assertFalse(cs._mqtt_sensor("mqtt-test", {"score": 100})["buzz"], "bíp một lần rồi xoá cờ")

    def test_router_noi_voi_cloud_server(self):
        cs = self.cs
        r = mb.SensorRouter(os.environ["DEVICE_TOKEN"], cs._mqtt_sensor, log=lambda *_: None)
        out = r.route("postureguard/Mqtt-Hoa/sensor", msg(token=os.environ["DEVICE_TOKEN"], score=45,
                                                         status="NGOI_XA"))
        self.assertEqual(out[0][1], "auto")
        self.assertEqual(cs.find_device("mqtt-hoa").sensor["status"], "NGOI_XA")


class TestFirmwareKhopServer(unittest.TestCase):
    """Firmware esp32_mqtt.ino phải dùng đúng chủ đề, trường JSON và bảng trạng thái như server."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "esp32_mqtt", "esp32_mqtt.ino"), encoding="utf-8") as f:
            cls.ino = f.read()

    def test_chu_de_va_prefix(self):
        self.assertIn(f'TOPIC_PREFIX = "{mb.PREFIX_DEFAULT}"', self.ino)
        for suffix in ("sensor", "online", "mode", "cmd"):
            self.assertIn(f'"%s/%s/{suffix}"', self.ino)

    def test_truong_json(self):
        for key in ("token",) + mb.SENSOR_KEYS:
            self.assertIn(f'doc["{key}"]', self.ino)

    def test_chan_theo_so_do(self):
        s3, classic = self.ino.split("#if CONFIG_IDF_TARGET_ESP32S3", 1)[1].split("#endif", 1)[0].split("#else", 1)
        pins = lambda block: dict(re.findall(r"#define (\w+_PIN)\s+(\d+)", block))
        self.assertEqual(pins(s3), {"TRIG_PIN": "5", "ECHO_PIN": "18", "IR_LEFT_PIN": "6",       # ESP32-S3 N16R8
                                    "IR_RIGHT_PIN": "7", "BUZZER_PIN": "16"})
        self.assertEqual(pins(classic), {"TRIG_PIN": "5", "ECHO_PIN": "18", "IR_LEFT_PIN": "32",
                                         "IR_RIGHT_PIN": "33", "BUZZER_PIN": "19"})
        for bad in ("19", "20", "35", "36", "37", "0", "3", "45", "46"):              # USB, PSRAM, chân khởi động
            self.assertNotIn(bad, pins(s3).values())

    def test_bang_cham_diem(self):
        got = dict((st, int(sc)) for st, sc in re.findall(r'st = "(\w+)";\s+sc = (\d+);', self.ino))
        self.assertEqual(got, {"KHONG_NGUOI": 100, "VAT_CAN": 20, "NGHIENG_TRAI": 40, "NGHIENG_PHAI": 40,
                               "CUI_GAP": 30, "NGOI_XA": 45, "CHUAN": 100, "BINH_THUONG": 80})

    def test_ir_xet_truoc_khoang_cach(self):
        """Nghiêng ra khỏi tia HC-SR04 (đo ≥ 80 cm) mà IR vẫn thấy → nghiêng, không phải không có người."""
        order = [st for st, _ in re.findall(r'st = "(\w+)";\s+sc = (\d+);', self.ino)]
        for st in ("VAT_CAN", "NGHIENG_TRAI", "NGHIENG_PHAI"):
            self.assertLess(order.index(st), order.index("KHONG_NGUOI"))

    def test_coi_keu_tu_5_giay(self):
        attention = self.ino.split("held >= ATTENTION_AFTER_MS && !attentionBeeped", 1)[1].split("}", 1)[0]
        ms = [int(m) for m in re.findall(r"beep\(\d+, (\d+)\)", attention)]
        self.assertTrue(ms and ms[0] >= 200, "mốc 5 s phải là tiếng còi nghe rõ, không phải tít 60 ms")
        self.assertIn("#define ATTENTION_AFTER_MS  5000", self.ino)
        self.assertIn("#define ALERT_AFTER_MS      15000", self.ino)

    def test_mac_dinh_gui_https(self):
        """Không cần broker: mặc định gửi thẳng /api/sensor, đúng header mà device_auth đọc."""
        self.assertRegex(self.ino, r"#define NET_MODE\s+NET_HTTPS")
        self.assertIn('"/api/sensor"', self.ino)
        self.assertIn('"X-Device-Token", SECRET_DEVICE_TOKEN', self.ino)
        self.assertIn('"X-Device-Id", DEVICE_ID', self.ino)
        for key in ("mode", "buzz", "reset"):               # câu trả lời của _ingest_sensor
            self.assertIn(f'doc["{key}"]', self.ino)
        self.assertIn('strcmp(m, "manual")', self.ino)
        self.assertIn("http.setReuse(true)", self.ino)
        # HiveMQ chỉ cần khi chọn NET_MQTT → bản HTTPS không đòi SECRET_MQTT_*
        https_setup = self.ino.split("#elif NET_MODE == NET_HTTPS\n  outQ", 1)[1].split("void loop()", 1)[0]
        self.assertNotIn("SECRET_MQTT", https_setup.split("#else", 1)[0])

    def test_khong_co_bi_mat_trong_firmware(self):
        self.assertIn('#include "secrets.h"', self.ino)
        self.assertNotRegex(self.ino, r'#define SECRET_\w+\s+"')


if __name__ == "__main__":
    unittest.main()
