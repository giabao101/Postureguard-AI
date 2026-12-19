"""
Kiểm thử chế độ "PC MINI GIỮ WEBCAM": edge_client báo device.camera_host = true → mọi trình duyệt
(điện thoại, máy tính) chỉ XEM webcam PC Mini, không mở camera riêng; đóng web trên PC Mini không ảnh hưởng.
Offline: TestClient + module giả cho cv2 / YOLO / Serial.
"""

import importlib
import os
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DEVICE_TOKEN", "token-test-123")
os.environ.setdefault("POSTURE_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

import cloud_server as cs  # noqa: E402
from test_pose_algorithms import good_person  # noqa: E402

DID, PIN = "pcmini-test", "135790"
JPEG = b"\xff\xd8" + b"P" * 300


def edge_headers():
    return {"X-Device-Token": os.environ["DEVICE_TOKEN"], "X-Device-Id": DID}


def push(client, camera_host=True, **stats):
    info = {"hostname": "PC-MINI", "lan_ip": "192.168.1.50", "pin_hash": cs.pin_hash(DID, PIN)}
    if camera_host is not None:
        info["camera_host"] = camera_host
    return client.post("/api/edge/state", json={"stats": {"total_alerts": 0, **stats}, "device": info},
                       headers=edge_headers())


class TestPcMiniGiuWebcam(unittest.TestCase):
    def setUp(self):
        with cs.lock:
            cs.devices.pop(DID, None)
        cs._fails_ip.clear()
        cs._fails_dev.clear()
        self.edge = TestClient(cs.app)

    def login(self):
        c = TestClient(cs.app)
        r = c.post("/api/login", json={"machine": DID, "pin": PIN})
        self.assertEqual(r.status_code, 200, r.text)
        return c

    def test_dien_thoai_chi_xem_webcam_pc_mini(self):
        push(self.edge, camera_active=True, last_status="GOOD_POSTURE")
        phone = self.login()                         # đăng nhập sau cùng → mang cam_owner, nhưng PC Mini vẫn giữ webcam
        s = phone.get("/api/stats").json()
        self.assertEqual(s["camera_source"], "pc-mini")
        self.assertTrue(s["pc_mini_camera"])
        self.assertTrue(s["camera_active"], "số liệu lấy từ PC Mini")
        body = {"kp": good_person().tolist(), "w": 640, "h": 480}
        for r in (phone.post("/api/camera/claim"), phone.post("/api/browser/pose", json=body),
                  phone.post("/api/browser/frame", content=JPEG, headers={"Content-Type": "image/jpeg"})):
            self.assertEqual(r.status_code, 409)
            self.assertEqual(r.json()["source"], "pc-mini", "điện thoại không được mở camera riêng")

    def test_bat_camera_tu_dien_thoai_gui_lenh_xuong_pc_mini(self):
        push(self.edge)
        phone = self.login()
        self.assertEqual(phone.post("/api/camera/on").json()["camera_source"], "pc-mini")
        cmds = [c["cmd"] for c in push(self.edge).json()["commands"]]
        self.assertIn("camera_on", cmds)

    def test_nguoi_vua_dang_nhap_van_duoc_tinh_la_nguoi_xem(self):
        push(self.edge)
        phone = self.login()
        self.assertEqual(phone.get("/api/current_frame").content, cs.STANDBY_JPEG)
        r = self.edge.post("/api/edge/frame", content=JPEG, headers={**edge_headers(), "Content-Type": "image/jpeg"})
        self.assertEqual(r.json()["viewers"], 1, "trước đây máy mang cam_owner bị bỏ qua → PC Mini không gửi ảnh")
        self.assertEqual(phone.get("/api/current_frame").content, JPEG)

    def test_pc_mini_tat_thi_bao_dang_tat_khong_dung_camera_dien_thoai(self):
        push(self.edge, camera_active=True, last_status="BAD_POSTURE", last_reason="Gù lưng")
        phone = self.login()
        cs.devices[DID].last_seen = time.time() - cs.EDGE_TIMEOUT - 5      # PC Mini mất kết nối
        s = phone.get("/api/stats").json()
        self.assertEqual(s["camera_source"], "pc-mini")
        self.assertFalse(s["edge_online"])
        self.assertFalse(s["camera_active"], "không hiện số liệu cũ như đang chạy")
        self.assertEqual(s["last_reason"], "PC Mini đang tắt")
        self.assertEqual(phone.post("/api/camera/claim").status_code, 409)

    def test_lau_khong_thay_pc_mini_thi_tro_lai_camera_trinh_duyet(self):
        push(self.edge)
        phone = self.login()
        dev = cs.devices[DID]
        dev.last_seen = dev.edge_camera_at = time.time() - cs.EDGE_CAMERA_STICKY - 1
        self.assertEqual(phone.get("/api/stats").json()["camera_source"], "browser")
        self.assertEqual(phone.post("/api/camera/claim").status_code, 200)

    def test_pc_mini_doi_cu_khong_bao_camera_host_giu_cach_cu(self):
        push(self.edge, camera_host=None)
        phone = self.login()
        self.assertEqual(phone.get("/api/stats").json()["camera_source"], "browser",
                         "edge_client cũ: trình duyệt đã đăng nhập vẫn được ưu tiên như trước")


class TestCanhBaoPcMiniDenDienThoai(unittest.TestCase):
    """PC Mini nhắc sau 15 s → điện thoại đang xem nhận alert (seq mới + câu đọc) để đọc giọng nói."""

    def setUp(self):
        with cs.lock:
            cs.devices.pop(DID, None)
        cs._fails_ip.clear()
        self.edge = TestClient(cs.app)

    def send(self, alerts):
        info = {"hostname": "PC-MINI", "pin_hash": cs.pin_hash(DID, PIN), "camera_host": True}
        return self.edge.post("/api/edge/state", headers=edge_headers(),
                              json={"stats": {"total_alerts": 1}, "alerts": alerts, "device": info})

    def test_canh_bao_15s_den_dien_thoai_kem_cau_doc(self):
        self.send([])
        phone = TestClient(cs.app)
        phone.post("/api/login", json={"machine": DID, "pin": PIN})
        seq0 = phone.get("/api/stats").json()["alert"]
        with mock.patch.object(cs.posture_memory, "log_posture_errors") as log:
            self.send([{"kind": "warning", "types": ["TRUNK_LEAN"], "reason": "Nghiêng người", "score": 55,
                        "code": "lean_left", "text": "Bạn đang nghiêng trái",
                        "speech": "Bạn đang nghiêng người sang trái, ngồi thẳng lại nhé."}])
        a = phone.get("/api/stats").json()["alert"]
        self.assertIsNone(seq0)
        self.assertEqual(a["seq"], 1)
        self.assertEqual(a["kind"], "warning")
        self.assertIn("nghiêng người sang trái", a["speech"])
        log.assert_called_once()

    def test_dong_vien_chi_doc_khong_ghi_loi(self):
        with mock.patch.object(cs.posture_memory, "log_posture_errors") as log:
            self.send([{"kind": "encourage", "text": "Tốt lắm", "speech": "Tốt lắm, giữ dáng ngồi này nhé."}])
        self.assertEqual(cs.devices[DID].last_alert["kind"], "encourage")
        log.assert_not_called()

    def test_edge_client_cu_khong_gui_kind_van_la_canh_bao(self):
        with mock.patch.object(cs.posture_memory, "log_posture_errors") as log:
            self.send([{"types": ["HUNCHED_BACK"], "reason": "Gù lưng", "score": 40}])
        self.assertEqual(cs.devices[DID].last_alert["kind"], "alert")
        self.assertEqual(cs.devices[DID].last_alert["types"], ["HUNCHED_BACK"])
        log.assert_called_once()


class TestWebTrenPcMiniDangGuiHinh(unittest.TestCase):
    """Không chạy edge_client, mở web trên PC Mini làm camera: điện thoại đăng nhập sau không được giành camera."""

    NAME = "pcweb-test"

    def setUp(self):
        with cs.lock:
            cs.devices.pop(self.NAME, None)
        cs._fails_ip.clear()
        cs._fails_dev.clear()

    def login(self, client, create=False):
        r = client.post("/api/login", json={"machine": self.NAME, "pin": "2468", "create": create})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["client_id"]

    def test_dien_thoai_dang_nhap_sau_chi_xem(self):
        pc, phone = TestClient(cs.app), TestClient(cs.app)
        pc_id = self.login(pc, create=True)
        pc.post("/api/camera/on")
        body = {"kp": good_person().tolist(), "w": 640, "h": 480}
        self.assertEqual(pc.post("/api/browser/pose", json=body).status_code, 200)   # PC Mini đang gửi hình
        self.login(phone)
        phone.post("/api/camera/on")                                               # bấm bật cam trên điện thoại
        s = phone.get("/api/stats").json()
        self.assertEqual(s["camera_owner"], pc_id, "điện thoại không giành camera của PC Mini đang chạy")
        self.assertTrue(s["camera_owner_live"])
        self.assertFalse(phone.get("/api/me").json()["camera_owner"])
        cs.devices[self.NAME].last_pose_post = 0
        self.assertEqual(pc.post("/api/browser/pose", json=body).status_code, 200, "PC Mini vẫn gửi được")

    def test_may_giu_camera_da_tat_thi_may_moi_nhan(self):
        pc, phone = TestClient(cs.app), TestClient(cs.app)
        self.login(pc, create=True)
        cs.devices[self.NAME].last_pose_post = time.time() - cs.OWNER_LIVE_SEC - 1   # web trên PC Mini đã đóng
        self.login(phone)
        self.assertTrue(phone.get("/api/me").json()["camera_owner"])


class TestMjpegItTre(unittest.TestCase):
    def test_kiem_tra_khung_moi_thuong_xuyen(self):
        self.assertLessEqual(cs.MJPEG_POLL, 0.05, "khung mới phải được đẩy trong ≤ 50 ms")


def load_edge_client(env):
    """Nạp edge_client với cv2 / YOLO / Serial giả (máy test không có ultralytics, opencv)."""
    fake_cv2 = types.SimpleNamespace(INTER_AREA=3, IMWRITE_JPEG_QUALITY=1,
                                     resize=mock.Mock(side_effect=lambda img, size, interpolation=None: ("resized", size)))
    fakes = {"cv2": fake_cv2, "hardware": mock.MagicMock(),
             "pose_detector": types.SimpleNamespace(PostureDetector=mock.MagicMock())}
    try:
        import requests  # noqa: F401
    except ImportError:                      # môi trường web (Render) không cài requests
        fakes["requests"] = mock.MagicMock()
    with mock.patch.dict(sys.modules, fakes), mock.patch.dict(os.environ, env):
        sys.modules.pop("edge_client", None)
        mod = importlib.import_module("edge_client")
    sys.modules.pop("edge_client", None)
    return mod, fake_cv2


class Img:
    def __init__(self, h, w):
        self.shape = (h, w, 3)


class TestEdgeClient(unittest.TestCase):
    def test_mac_dinh_bao_giu_webcam_va_thu_nho_anh(self):
        mod, cv2 = load_edge_client({"EDGE_CAMERA_HOST": "", "STREAM_WIDTH": "480"})
        self.assertTrue(mod.DEVICE_INFO["camera_host"])
        self.assertEqual(mod.shrink(Img(720, 1280)), ("resized", (480, 270)))
        small = Img(240, 320)
        self.assertIs(mod.shrink(small), small, "ảnh đã nhỏ thì để nguyên")
        cv2.resize.assert_called_once()

    def test_tat_giu_webcam_bang_env(self):
        mod, _ = load_edge_client({"EDGE_CAMERA_HOST": "0"})
        self.assertFalse(mod.DEVICE_INFO["camera_host"])

    def test_lan_nhac_gui_len_kem_cau_doc(self):
        mod, _ = load_edge_client({})
        from camera_fsm import Action
        mod.state["voice_enabled"] = False
        mod.execute([Action("warning", ["TRUNK_LEAN"], "Nghiêng", {"code": "lean_left", "text": "Nghiêng trái",
                                                                    "speech": "Ngồi thẳng lại nhé"}),
                     Action("alert", ["TRUNK_LEAN"], "Nghiêng", quiet=True)])
        self.assertEqual(len(mod.pending_alerts), 1, "đợt đã nhắc (quiet) không gửi lại")
        a = mod.pending_alerts[0]
        self.assertEqual((a["kind"], a["code"], a["speech"]), ("warning", "lean_left", "Ngồi thẳng lại nhé"))

    def test_chi_mot_ban_chay_cung_luc(self):
        mod, _ = load_edge_client({"EDGE_LOCK_PORT": "47399"})
        first = mod.single_instance()
        try:
            with self.assertRaises(SystemExit):
                mod.single_instance()
        finally:
            first.close()


if __name__ == "__main__":
    unittest.main()
