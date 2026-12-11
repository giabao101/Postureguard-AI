"""
Kiểm thử chế độ "camera của trình duyệt": bộ chấm điểm trên Render (browser_engine) và luồng
đăng nhập → giữ camera → gửi điểm khớp → nhắc nhở / ESP32 bật camera. Offline, đồng hồ giả.
"""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DEVICE_TOKEN", "token-test-123")
os.environ.setdefault("POSTURE_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

import browser_engine as be  # noqa: E402
import cloud_server as cs  # noqa: E402
from test_pose_algorithms import HEAD, good_person  # noqa: E402

W, H = 640, 480


def hunched():
    kp = good_person()
    for i in HEAD:
        kp[i, 1] += 32
    return kp


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def feed(engine, clock, kp, seconds, fps=5):
    acts = []
    for _ in range(int(seconds * fps)):
        _, a = engine.process_pose(kp if kp is None else kp.copy(), W, H)
        acts += a
        clock.t += 1 / fps
    return acts


class TestBoChamDiem(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.e = be.BrowserEngine(clock=self.clock, log=lambda *_: None)

    def test_kiem_tra_du_lieu(self):
        kp, w, h = be.validate_keypoints(good_person().tolist(), W, H)
        self.assertEqual(kp.shape, (17, 3))
        self.assertIsNone(be.validate_keypoints(None, W, H)[0])
        for bad in ([[1, 2, 3]] * 5, [[1, 2]] * 17, [[float("nan"), 1, 1]] * 17):
            with self.assertRaises(ValueError):
                be.validate_keypoints(bad, W, H)
        with self.assertRaises(ValueError):
            be.validate_keypoints(None, 5, 5)

    def test_ngoi_dung_va_hieu_chuan(self):
        self.e.camera_on()
        feed(self.e, self.clock, good_person(), 4)
        snap = self.e.snapshot()
        self.assertEqual(snap["last_status"], "GOOD_POSTURE")
        self.assertTrue(snap["calibration"]["calibrated"])
        self.assertGreaterEqual(snap["last_metrics"]["posture_score"], 95)

    def test_gu_lung_du_lau_thi_nhac(self):
        self.e.camera_on()
        feed(self.e, self.clock, good_person(), 4)                 # hiệu chuẩn
        acts = feed(self.e, self.clock, hunched(), 14)
        self.assertEqual([a.kind for a in acts], [], "sai < 15 s: chưa nhắc")
        self.assertEqual(self.e.snapshot()["posture_stage"], "attention")
        acts = feed(self.e, self.clock, hunched(), 3)
        # Bật cam bằng tay = thủ công, giờ mặc định VẪN nhắc. Sai > 15 s: "warning" theo điểm và "alert" cũ
        # của FSM cùng tới mốc 15 s nhưng cả đợt chỉ MỘT lần nhắc (cái sau im lặng)
        loud = [a for a in acts if a.kind in ("warning", "alert") and not a.quiet]
        self.assertEqual(len(loud), 1)
        self.assertIn("HUNCHED_BACK", loud[0].alerts)
        self.assertEqual(self.e.snapshot()["total_alerts"], 1)

    def test_cam_bien_bat_cam_ai_thay_tot_thi_tat(self):
        self.e.on_sensor(20)
        self.clock.t += 3.1
        acts = self.e.on_sensor(20)
        self.assertEqual([a.kind for a in acts], ["camera_on"])
        self.assertTrue(self.e.snapshot()["camera_active"])
        acts = feed(self.e, self.clock, good_person(), 4)
        self.assertEqual([a.kind for a in acts], ["camera_off"])
        self.assertFalse(self.e.snapshot()["camera_active"])

    def test_khong_co_nguoi(self):
        self.e.camera_on()
        res, _ = self.e.process_pose(None, W, H)
        self.assertFalse(res["person"])
        self.assertEqual(self.e.snapshot()["last_status"], "NO_PERSON")


class TestLuongWeb(unittest.TestCase):
    def setUp(self):
        with cs.lock:
            for did in [d for d in cs.devices if d.startswith("cam-")]:
                del cs.devices[did]
        cs._fails_ip.clear()
        cs._fails_dev.clear()

    def login(self, client, name="cam-test", pin="2468", create=True):
        return client.post("/api/login", json={"machine": name, "pin": pin, "create": create})

    def test_tao_may_roi_dang_nhap_lai(self):
        a = TestClient(cs.app)
        r = self.login(a)
        self.assertEqual(r.status_code, 200)
        cid = r.json()["client_id"]
        me = a.get("/api/me").json()
        self.assertEqual(me["client_id"], cid)
        self.assertTrue(me["camera_owner"])
        b = TestClient(cs.app)
        self.assertEqual(self.login(b, pin="0000", create=True).status_code, 401, "tên đã có người dùng")
        self.assertEqual(self.login(b, create=False).status_code, 200)

    def test_dang_nhap_may_nao_giu_camera_may_do(self):
        laptop, phone = TestClient(cs.app), TestClient(cs.app)
        self.login(laptop)
        self.login(phone, create=False)                       # đăng nhập sau → giữ camera
        self.assertTrue(phone.get("/api/me").json()["camera_owner"])
        self.assertFalse(laptop.get("/api/me").json()["camera_owner"])
        body = {"kp": good_person().tolist(), "w": W, "h": H}
        self.assertEqual(laptop.post("/api/browser/pose", json=body).status_code, 409)
        laptop.post("/api/camera/claim")
        self.assertTrue(laptop.get("/api/me").json()["camera_owner"])
        self.assertEqual(laptop.post("/api/browser/pose", json=body).status_code, 200)

    def test_gui_diem_khop(self):
        c = TestClient(cs.app)
        self.login(c)
        c.post("/api/camera/on")
        r = c.post("/api/browser/pose", json={"kp": good_person().tolist(), "w": W, "h": H})
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertTrue(d["person"])
        self.assertTrue(d["camera_active"])
        self.assertEqual(len(d["keypoints"]), 17)
        import time as _t
        cs.devices["cam-test"].last_pose_post = _t.time()          # vừa gửi xong (không phụ thuộc tốc độ máy test)
        self.assertEqual(c.post("/api/browser/pose", json={"kp": [[1, 2]], "w": W, "h": H}).status_code, 429,
                         "gửi dồn dập → bị giới hạn trước cả khi kiểm tra dữ liệu")
        cs.devices["cam-test"].last_pose_post = 0
        self.assertEqual(c.post("/api/browser/pose", json={"kp": [[1, 2]], "w": W, "h": H}).status_code, 400)
        s = c.get("/api/stats").json()
        self.assertEqual(s["camera_source"], "browser")
        self.assertEqual(s["camera_owner"], c.get("/api/me").json()["client_id"])

    def test_esp32_khong_bat_camera(self):
        c = TestClient(cs.app)
        self.login(c)
        dev = cs.devices["cam-test"]
        clock = Clock()
        dev.engine = be.BrowserEngine(clock=clock, log=lambda *_: None)
        h = {"X-Device-Token": "token-test-123", "X-Device-Id": "cam-test"}
        c.post("/api/sensor", json={"score": 30, "status": "CUI_GAP"}, headers=h)
        clock.t += 3.2
        r = c.post("/api/sensor", json={"score": 30, "status": "CUI_GAP"}, headers=h).json()
        self.assertEqual(r["mode"], "auto")
        self.assertFalse(c.get("/api/stats").json()["camera_active"], "chế độ 1 tách rời camera: cảm biến không mở camera")

    def test_canh_bao_den_trinh_duyet_va_esp32(self):
        c = TestClient(cs.app)
        self.login(c)
        dev = cs.devices["cam-test"]
        clock = Clock()
        dev.engine = be.BrowserEngine(clock=clock, log=lambda *_: None)
        dev.engine.camera_on()
        for kp, secs in ((good_person(), 4), (hunched(), 17)):
            for _ in range(int(secs * 5)):
                _, acts = dev.engine.process_pose(kp.copy(), W, H)
                cs._handle_actions(dev, acts)
                clock.t += 0.2
        s = c.get("/api/stats").json()
        self.assertEqual(s["alert"]["seq"], 1)
        self.assertIn("HUNCHED_BACK", s["alert"]["types"])
        h = {"X-Device-Token": "token-test-123", "X-Device-Id": "cam-test"}
        self.assertTrue(c.post("/api/sensor", json={"score": 100}, headers=h).json()["buzz"])

    def test_khach_xem_video_tu_may_giu_camera(self):
        laptop = TestClient(cs.app)
        self.login(laptop)
        code = laptop.post("/api/link/create").json()["code"]
        phone = TestClient(cs.app)
        self.assertEqual(phone.post("/api/link/use", json={"code": code}).status_code, 200)
        dev = cs.devices["cam-test"]
        laptop.get("/api/current_frame")                      # máy giữ cam tự xem → không tính
        self.assertEqual(dev.viewers(), 0, "không ai khác xem → laptop không phải gửi ảnh")
        self.assertEqual(phone.get("/api/current_frame").content, cs.STANDBY_JPEG)
        self.assertEqual(dev.viewers(), 1)
        jpeg = b"\xff\xd8" + b"L" * 200
        r = laptop.post("/api/browser/frame", content=jpeg, headers={"Content-Type": "image/jpeg"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["viewers"], 1)
        self.assertEqual(phone.get("/api/current_frame").content, jpeg, "khách thấy hình từ laptop")
        self.assertEqual(phone.post("/api/browser/frame", content=jpeg).status_code, 409,
                         "máy chỉ xem không gửi ảnh được")
        # Khách bấm "Dùng camera máy này" → camera chuyển sang điện thoại, laptop thành máy xem
        phone.post("/api/camera/claim")
        self.assertEqual(laptop.post("/api/browser/frame", content=jpeg).status_code, 409)
        laptop.get("/api/current_frame")
        dev.frame_ts = 0
        self.assertEqual(phone.post("/api/browser/frame", content=jpeg,
                                    headers={"Content-Type": "image/jpeg"}).json()["viewers"], 1)

    def test_anh_khong_hop_le(self):
        c = TestClient(cs.app)
        self.login(c)
        self.assertEqual(c.post("/api/browser/frame", content=b"khong-phai-jpeg").status_code, 400)
        big = b"\xff\xd8" + b"0" * (cs.BROWSER_FRAME_MAX + 1)
        self.assertEqual(c.post("/api/browser/frame", content=big).status_code, 413)

    def test_render_khoi_dong_lai_van_giu_dang_nhap(self):
        c = TestClient(cs.app)
        self.login(c)
        cid = c.get("/api/me").json()["client_id"]
        with cs.lock:
            del cs.devices["cam-test"]                        # mô phỏng Render ngủ dậy, mất bộ nhớ
        self.assertEqual(c.get("/api/stats").status_code, 200)
        self.assertEqual(cs.devices["cam-test"].cam_owner, cid)
        self.assertEqual(self.login(TestClient(cs.app), create=False).status_code, 200, "PIN khôi phục từ cookie")

    def test_cookie_sua_bam_pin_bi_tu_choi(self):
        c = TestClient(cs.app)
        self.login(c)
        raw = c.cookies.get(cs.COOKIE)
        parts = raw.split("|")
        parts[3] = "0" * 64
        c.cookies.set(cs.COOKIE, "|".join(parts))
        self.assertEqual(c.get("/api/stats").status_code, 401)


if __name__ == "__main__":
    unittest.main()
