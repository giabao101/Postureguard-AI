"""
Kiểm thử "tự nhận máy": mở trang là có máy (không đăng nhập), mã liên kết 6 số / QR cho máy khác,
đặt tên + PIN dự phòng, khôi phục sau khi Render khởi động lại, chống tạo máy hàng loạt.
"""

import os
import re
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("DEVICE_TOKEN", "token-test-123")
os.environ.setdefault("POSTURE_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))

from fastapi.testclient import TestClient  # noqa: E402

import cloud_server as cs  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        with cs.lock:
            for did in [d for d, dev in cs.devices.items()
                        if dev.auto or re.fullmatch(r"may-[a-z2-9]{4}", d) or d.startswith("bo-")]:
                del cs.devices[did]
            cs._links.clear()
            cs._auto_by_ip.clear()
        cs._fails_ip.clear()
        cs._fails_dev.clear()

    def open_new(self):
        c = TestClient(cs.app)
        r = c.get("/", follow_redirects=False)
        self.assertEqual(r.status_code, 200)
        return c, c.get("/api/me").json()


class TestTuNhanMay(Base):
    def test_mo_trang_la_co_may(self):
        c, me = self.open_new()
        self.assertRegex(me["id"], r"^may-[a-z2-9]{4}$")
        self.assertTrue(me["auto"])
        self.assertFalse(me["has_pin"])
        self.assertTrue(me["camera_owner"], "máy vừa mở giữ camera")
        self.assertEqual(c.get("/api/stats").status_code, 200)

    def test_mo_lai_van_la_may_cu(self):
        c, me = self.open_new()
        c.get("/")
        self.assertEqual(c.get("/api/me").json()["id"], me["id"])

    def test_hai_trinh_duyet_hai_may_khac_nhau(self):
        _, a = self.open_new()
        _, b = self.open_new()
        self.assertNotEqual(a["id"], b["id"])

    def test_render_khoi_dong_lai(self):
        c, me = self.open_new()
        with cs.lock:
            del cs.devices[me["id"]]
        again = c.get("/api/me").json()
        self.assertEqual(again["id"], me["id"], "cookie khôi phục đúng mã máy cũ")
        self.assertTrue(again["auto"])

    def test_esp32_gui_truoc_khi_trinh_duyet_quay_lai(self):
        """Render khởi động lại → ESP32 (4 s/tin) luôn gửi trước trình duyệt → máy được tạo 'trống quyền'.
        Cookie đã ký vẫn phải nhận lại đúng máy, không bị cấp mã mới (lỗi may-djd5 → may-pt3a)."""
        c, me = self.open_new()
        with cs.lock:
            del cs.devices[me["id"]]
        esp = TestClient(cs.app)
        r = esp.post("/api/sensor", headers={"X-Device-Token": cs.DEVICE_TOKEN, "X-Device-Id": me["id"]},
                     json={"status": "CHUAN", "score": 100, "distance_cm": 21, "ir_left": 0, "ir_right": 0})
        self.assertEqual(r.status_code, 200)
        c.get("/")
        again = c.get("/api/me").json()
        self.assertEqual(again["id"], me["id"], "giữ mã máy cũ dù ESP32 gửi trước")
        self.assertTrue(again["auto"])
        self.assertEqual(c.get("/api/stats").json()["sensor"]["status"], "CHUAN", "thấy luôn số liệu ESP32")

    def test_may_chi_co_esp32_khong_bi_chiem_bang_cookie_gia(self):
        esp = TestClient(cs.app)
        esp.post("/api/sensor", headers={"X-Device-Token": cs.DEVICE_TOKEN, "X-Device-Id": "may-esp9"},
                 json={"status": "CHUAN", "score": 100})
        c = TestClient(cs.app)
        did, cid, exp = "may-esp9", "x" * 20, int(time.time()) + 999
        c.cookies.set(cs.COOKIE, f"{did}|{cid}|{exp}|{'0' * 64}|{'f' * 64}")    # chữ ký sai
        self.assertEqual(c.get("/api/stats").status_code, 401)

    def test_khong_gia_mao_duoc_may_tu_nhan(self):
        c = TestClient(cs.app)
        did, cid, exp = "may-gia1", "x" * 20, int(time.time()) + 999
        fake = "0" * 64
        real = cs._sign(did, cid, exp, fake)
        wrong = real[:-1] + ("1" if real[-1] != "1" else "2")     # chắc chắn khác chữ ký thật
        c.cookies.set(cs.COOKIE, f"{did}|{cid}|{exp}|{fake}|{wrong}")
        self.assertEqual(c.get("/api/stats").status_code, 401)

    def test_may_tu_nhan_khong_dang_nhap_bang_pin(self):
        _, me = self.open_new()
        other = TestClient(cs.app)
        r = other.post("/api/login", json={"machine": me["id"], "pin": "1234", "create": True})
        self.assertEqual(r.status_code, 401)
        self.assertIn("chưa đặt PIN", r.json()["error"])

    def test_chong_tao_may_hang_loat(self):
        for _ in range(cs.MAX_AUTO_PER_IP_HOUR):
            self.open_new()
        r = TestClient(cs.app).get("/", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertIn("err=limit", r.headers["location"])

    def test_don_may_khong_hoat_dong(self):
        _, me = self.open_new()
        cs._purge_idle_auto(now=time.time() + cs.AUTO_IDLE_PURGE + 10)
        self.assertNotIn(me["id"], cs.devices)


class TestLienKet(Base):
    def test_ma_6_so(self):
        laptop, me = self.open_new()
        d = laptop.post("/api/link/create").json()
        self.assertRegex(d["code"], r"^\d{6}$")
        self.assertTrue(d["url"].endswith(f"/?link={d['code']}"))
        phone = TestClient(cs.app)
        r = phone.post("/api/link/use", json={"code": d["code"][:3] + " " + d["code"][3:]})
        self.assertEqual(r.status_code, 200, r.text)
        pme = phone.get("/api/me").json()
        self.assertEqual(pme["id"], me["id"])
        self.assertFalse(pme["camera_owner"], "điện thoại liên kết chỉ xem, laptop vẫn giữ camera")
        self.assertEqual(TestClient(cs.app).post("/api/link/use", json={"code": d["code"]}).status_code, 401,
                         "mã chỉ dùng một lần")

    def test_quet_qr(self):
        laptop, me = self.open_new()
        d = laptop.post("/api/link/create").json()
        phone = TestClient(cs.app)
        r = phone.get(f"/?link={d['code']}", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(r.headers["location"], "/")
        self.assertEqual(phone.get("/api/me").json()["id"], me["id"])

    def test_ma_het_han_va_sai(self):
        laptop, _ = self.open_new()
        d = laptop.post("/api/link/create").json()
        with cs.lock:
            cs._links[d["code"]] = (cs._links[d["code"]][0], time.time() - 1)
        self.assertEqual(TestClient(cs.app).post("/api/link/use", json={"code": d["code"]}).status_code, 401)
        r = TestClient(cs.app).get("/?link=000000", follow_redirects=False)
        self.assertIn("err=link", r.headers["location"])

    def test_chong_do_ma(self):
        c = TestClient(cs.app)
        for i in range(cs.MAX_FAIL_PER_IP):
            c.post("/api/link/use", json={"code": f"{i:06d}"})
        laptop, _ = self.open_new()
        d = laptop.post("/api/link/create").json()
        r = c.post("/api/link/use", json={"code": d["code"]})
        self.assertEqual(r.status_code, 401)
        self.assertIn("quá nhiều", r.json()["error"])

    def test_moi_may_mot_ma(self):
        laptop, _ = self.open_new()
        a = laptop.post("/api/link/create").json()["code"]
        b = laptop.post("/api/link/create").json()["code"]
        self.assertNotIn(a, cs._links)
        self.assertIn(b, cs._links)


class TestDatTenPin(Base):
    def test_dat_pin_roi_dang_nhap_lai(self):
        c, me = self.open_new()
        r = c.post("/api/device/setup", json={"name": "bo-laptop-vy", "pin": "2468"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["device"]["id"], "bo-laptop-vy")
        self.assertEqual(c.get("/api/me").json()["id"], "bo-laptop-vy", "cookie được cấp lại theo tên mới")
        self.assertNotIn(me["id"], cs.devices)
        fresh = TestClient(cs.app)
        self.assertEqual(fresh.post("/api/login", json={"machine": "bo-laptop-vy", "pin": "2468"}).status_code, 200)

    def test_trung_ten(self):
        c1, _ = self.open_new()
        c1.post("/api/device/setup", json={"name": "bo-trung", "pin": "1111"})
        c2, _ = self.open_new()
        r = c2.post("/api/device/setup", json={"name": "bo-trung", "pin": "2222"})
        self.assertEqual(r.status_code, 409)

    def test_pin_qua_ngan(self):
        c, _ = self.open_new()
        self.assertEqual(c.post("/api/device/setup", json={"pin": "12"}).status_code, 400)

    def test_giu_ma_chi_dat_pin(self):
        c, me = self.open_new()
        r = c.post("/api/device/setup", json={"pin": "9999"}).json()
        self.assertEqual(r["device"]["id"], me["id"])
        self.assertTrue(c.get("/api/me").json()["has_pin"])


class TestGiaoDien(unittest.TestCase):
    def test_trang_co_bang_may_nay_va_lien_ket(self):
        import dashboard_html as d
        for key in ("openDevicePanel", "createLinkCode", "saveDevicePin", "qrcode-generator/1.4.4"):
            self.assertIn(key, d.DASHBOARD_HTML)
        self.assertIn("/api/link/use", d.LOGIN_HTML)
        self.assertTrue(re.search(r"Không bắt buộc đăng nhập", d.LOGIN_HTML))


if __name__ == "__main__":
    unittest.main()
