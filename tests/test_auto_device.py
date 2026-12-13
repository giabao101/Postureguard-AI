"""
Kiểm thử TÀI KHOẢN + máy: phải đăng nhập mới vào trang chính, đăng ký tạo máy "may-xxxx" (mã cho ESP32),
mật khẩu lưu dạng băm, đổi mật khẩu thì phiên cũ hết hạn, máy tự nhận cũ đăng ký giữ nguyên mã máy,
khôi phục sau khi Render khởi động lại, mã liên kết 6 số / QR, PIN dự phòng cho máy cũ, ứng dụng cài đặt (PWA).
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
os.environ["PG_PW_ITER"] = "2000"          # băm nhanh cho test (thật: 260.000 vòng)

from fastapi.testclient import TestClient  # noqa: E402

import accounts  # noqa: E402
import cloud_server as cs  # noqa: E402
import storage  # noqa: E402

PW = "mat-khau-123"
_n = [0]


def uname():
    _n[0] += 1
    return f"u{int(time.time() * 1000) % 10_000_000}{_n[0]}"


class Base(unittest.TestCase):
    def setUp(self):
        with cs.lock:
            for did in [d for d, dev in cs.devices.items()
                        if dev.auto or dev.account or re.fullmatch(r"may-[a-z2-9]{4}", d) or d.startswith("bo-")]:
                del cs.devices[did]
            cs._links.clear()
            cs._auto_by_ip.clear()
        cs._fails_ip.clear()
        cs._fails_dev.clear()

    def open_new(self, username=None):
        """Trình duyệt mới đăng ký tài khoản → (client, /api/me)."""
        c = TestClient(cs.app)
        r = c.post("/api/register", json={"username": username or uname(), "password": PW})
        self.assertEqual(r.status_code, 200, r.text)
        return c, c.get("/api/me").json()

    def legacy_auto(self):
        """Trình duyệt còn cookie của 'máy tự nhận' kiểu cũ (chưa có tài khoản, chưa có PIN)."""
        dev = cs.new_auto_device()
        cid = cs.new_client_id()
        dev.cam_owner = cid
        c = TestClient(cs.app)
        c.cookies.set(cs.COOKIE, cs.make_session(dev, cid))
        return c, dev.id


class TestPhaiDangNhap(Base):
    def test_chua_dang_nhap_ve_trang_login(self):
        r = TestClient(cs.app).get("/", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(r.headers["location"], "/login")
        self.assertEqual(len([d for d in cs.devices.values() if d.auto]), 0, "không tự tạo máy khi chưa đăng nhập")

    def test_dang_ky_roi_vao_trang(self):
        name = uname()
        c, me = self.open_new(name)
        self.assertRegex(me["id"], r"^may-[a-z2-9]{4}$")
        self.assertEqual(me["account"], name)
        self.assertFalse(me["auto"])
        self.assertTrue(me["camera_owner"])
        self.assertEqual(c.get("/", follow_redirects=False).status_code, 200)
        self.assertEqual(c.get("/api/stats").status_code, 200)

    def test_hai_tai_khoan_hai_may_khac_nhau(self):
        _, a = self.open_new()
        _, b = self.open_new()
        self.assertNotEqual(a["id"], b["id"])

    def test_dang_nhap_tren_may_khac(self):
        name = uname()
        laptop, me = self.open_new(name)
        phone = TestClient(cs.app)
        r = phone.post("/api/account/login", json={"username": name.upper(), "password": PW})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(phone.get("/api/me").json()["id"], me["id"], "cùng tài khoản → cùng máy, cùng số liệu")
        self.assertTrue(phone.get("/api/me").json()["camera_owner"], "đăng nhập ở đâu, camera ở đó")
        self.assertFalse(laptop.get("/api/me").json()["camera_owner"])

    def test_sai_mat_khau_va_ten_khong_co_cung_mot_loi(self):
        name = uname()
        self.open_new(name)
        a = TestClient(cs.app).post("/api/account/login", json={"username": name, "password": "sai-mat-khau"})
        b = TestClient(cs.app).post("/api/account/login", json={"username": "khong-co-ai", "password": PW})
        self.assertEqual(a.status_code, 401)
        self.assertEqual(b.status_code, 401)
        self.assertEqual(a.json()["error"], b.json()["error"], "không lộ tên nào đã có")

    def test_trung_ten(self):
        name = uname()
        self.open_new(name)
        r = TestClient(cs.app).post("/api/register", json={"username": name, "password": PW})
        self.assertEqual(r.status_code, 409)
        self.assertIn("đã có người dùng", r.json()["error"])

    def test_ten_va_mat_khau_khong_hop_le(self):
        c = TestClient(cs.app)
        for body in ({"username": "ab", "password": PW}, {"username": "có dấu", "password": PW},
                     {"username": uname(), "password": "1234567"}, {"username": uname(), "password": "11111111"}):
            with self.subTest(body=body):
                self.assertEqual(c.post("/api/register", json=body).status_code, 400)
        self.assertEqual(len([d for d in cs.devices.values() if d.account]), 0)

    def test_mat_khau_chi_luu_dang_bam(self):
        name = uname()
        self.open_new(name)
        row = accounts.get(name)
        self.assertNotIn(PW, " ".join(str(v) for v in row.values()))
        self.assertEqual(len(row["salt"]), 32, "muối 16 byte ngẫu nhiên")
        self.assertEqual(len(row["pw_hash"]), 64)

    def test_chong_do_mat_khau(self):
        name = uname()
        self.open_new(name)
        c = TestClient(cs.app)
        for _ in range(cs.MAX_FAIL_PER_IP):
            c.post("/api/account/login", json={"username": name, "password": "doan-sai-1"})
        r = c.post("/api/account/login", json={"username": name, "password": PW})
        self.assertEqual(r.status_code, 429, "đúng mật khẩu cũng bị chặn khi đang khoá")

    def test_chong_tao_hang_loat(self):
        for _ in range(cs.MAX_AUTO_PER_IP_HOUR):
            self.open_new()
        r = TestClient(cs.app).post("/api/register", json={"username": uname(), "password": PW})
        self.assertEqual(r.status_code, 429)

    def test_dang_xuat(self):
        c, _ = self.open_new()
        c.post("/api/logout")
        self.assertEqual(c.get("/api/stats").status_code, 401)
        self.assertEqual(c.get("/", follow_redirects=False).headers["location"], "/login")


class TestDoiMatKhau(Base):
    def test_doi_mat_khau_phien_khac_het_han(self):
        name = uname()
        a, me = self.open_new(name)
        b = TestClient(cs.app)
        b.post("/api/account/login", json={"username": name, "password": PW})
        r = a.post("/api/account/password", json={"old": PW, "new": "mat-khau-moi-456"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(a.get("/api/me").status_code, 200, "trình duyệt vừa đổi vẫn đăng nhập")
        self.assertEqual(b.get("/api/me").status_code, 401, "trình duyệt khác phải đăng nhập lại")
        fresh = TestClient(cs.app)
        self.assertEqual(fresh.post("/api/account/login", json={"username": name, "password": PW}).status_code, 401)
        self.assertEqual(fresh.post("/api/account/login",
                                    json={"username": name, "password": "mat-khau-moi-456"}).status_code, 200)

    def test_sai_mat_khau_cu(self):
        a, _ = self.open_new()
        r = a.post("/api/account/password", json={"old": "khong-dung-1", "new": "mat-khau-moi-456"})
        self.assertEqual(r.status_code, 401)

    def test_cookie_mat_khau_cu_khong_mo_lai_duoc_sau_khi_khoi_dong_lai(self):
        name = uname()
        a, me = self.open_new(name)
        b = TestClient(cs.app)
        b.post("/api/account/login", json={"username": name, "password": PW})
        a.post("/api/account/password", json={"old": PW, "new": "mat-khau-moi-456"})
        with cs.lock:
            del cs.devices[me["id"]]                     # Render khởi động lại
        self.assertEqual(b.get("/api/me").status_code, 401, "dấu lấy từ CSDL, cookie cũ không dùng được")
        self.assertEqual(a.get("/api/me").json()["account"], name)


class TestKhoiDongLai(Base):
    def test_render_khoi_dong_lai(self):
        name = uname()
        c, me = self.open_new(name)
        with cs.lock:
            del cs.devices[me["id"]]
        again = c.get("/api/me").json()
        self.assertEqual(again["id"], me["id"], "cookie khôi phục đúng mã máy cũ")
        self.assertEqual(again["account"], name)

    def test_tai_khoan_mat_khoi_csdl_thi_phai_dang_nhap_lai(self):
        """SQLite trên ổ tạm của Render bị xoá → cookie tài khoản không được âm thầm biến thành 'máy có PIN'."""
        name = uname()
        c, me = self.open_new(name)
        storage.execute("DELETE FROM accounts WHERE username = ?", (name,))
        with cs.lock:
            del cs.devices[me["id"]]
        self.assertEqual(c.get("/api/me").status_code, 401)
        self.assertEqual(c.get("/", follow_redirects=False).headers["location"], "/login")

    def test_may_co_pin_van_khoi_phuc_sau_khi_khoi_dong_lai(self):
        c, _ = self.legacy_auto()
        c.post("/api/device/setup", json={"name": "bo-pin-rs", "pin": "2468"})
        with cs.lock:
            del cs.devices["bo-pin-rs"]
        self.assertEqual(c.get("/api/me").json()["id"], "bo-pin-rs")
        self.assertTrue(c.get("/api/me").json()["has_pin"])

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
        self.assertEqual(c.get("/", follow_redirects=False).status_code, 200)
        self.assertEqual(c.get("/api/me").json()["id"], me["id"], "giữ mã máy cũ dù ESP32 gửi trước")
        self.assertEqual(c.get("/api/stats").json()["sensor"]["status"], "CHUAN", "thấy luôn số liệu ESP32")

    def test_khong_chiem_may_cua_tai_khoan_bang_pin(self):
        c, me = self.open_new()
        with cs.lock:
            del cs.devices[me["id"]]
        TestClient(cs.app).post("/api/sensor", headers={"X-Device-Token": cs.DEVICE_TOKEN, "X-Device-Id": me["id"]},
                                json={"status": "CHUAN", "score": 100})
        r = TestClient(cs.app).post("/api/login", json={"machine": me["id"], "pin": "1234", "create": True})
        self.assertEqual(r.status_code, 401)
        self.assertIn("thuộc một tài khoản", r.json()["error"])
        self.assertEqual(c.get("/api/me").status_code, 200, "chủ máy vẫn vào được")

    def test_may_chi_co_esp32_khong_bi_chiem_bang_cookie_gia(self):
        esp = TestClient(cs.app)
        esp.post("/api/sensor", headers={"X-Device-Token": cs.DEVICE_TOKEN, "X-Device-Id": "may-esp9"},
                 json={"status": "CHUAN", "score": 100})
        c = TestClient(cs.app)
        did, cid, exp = "may-esp9", "x" * 20, int(time.time()) + 999
        c.cookies.set(cs.COOKIE, f"{did}|{cid}|{exp}|{'0' * 64}|{'f' * 64}")    # chữ ký sai
        self.assertEqual(c.get("/api/stats").status_code, 401)

    def test_khong_gia_mao_duoc_cookie(self):
        c = TestClient(cs.app)
        did, cid, exp = "may-gia1", "x" * 20, int(time.time()) + 999
        fake = "0" * 64
        real = cs._sign(did, cid, exp, fake)
        wrong = real[:-1] + ("1" if real[-1] != "1" else "2")     # chắc chắn khác chữ ký thật
        c.cookies.set(cs.COOKIE, f"{did}|{cid}|{exp}|{fake}|{wrong}")
        self.assertEqual(c.get("/api/stats").status_code, 401)


class TestMayCu(Base):
    def test_may_tu_nhan_cu_phai_dang_ky_va_giu_ma_may(self):
        c, did = self.legacy_auto()
        r = c.get("/", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(r.headers["location"], "/login?claim=1")
        name = uname()
        r = c.post("/api/register", json={"username": name, "password": PW})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["device"]["id"], did, "ESP32 không phải nạp lại mã máy")
        self.assertEqual(c.get("/", follow_redirects=False).status_code, 200)
        fresh = TestClient(cs.app)
        fresh.post("/api/account/login", json={"username": name, "password": PW})
        self.assertEqual(fresh.get("/api/me").json()["id"], did)

    def test_may_tu_nhan_khong_dang_nhap_bang_pin(self):
        _, did = self.legacy_auto()
        r = TestClient(cs.app).post("/api/login", json={"machine": did, "pin": "1234", "create": True})
        self.assertEqual(r.status_code, 401)
        self.assertIn("chưa đặt PIN", r.json()["error"])

    def test_don_may_khong_hoat_dong(self):
        _, did = self.legacy_auto()
        cs._purge_idle_auto(now=time.time() + cs.AUTO_IDLE_PURGE + 10)
        self.assertNotIn(did, cs.devices)

    def test_dat_pin_roi_dang_nhap_lai(self):
        c, did = self.legacy_auto()
        r = c.post("/api/device/setup", json={"name": "bo-laptop-vy", "pin": "2468"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["device"]["id"], "bo-laptop-vy")
        self.assertEqual(c.get("/api/me").json()["id"], "bo-laptop-vy", "cookie được cấp lại theo tên mới")
        self.assertNotIn(did, cs.devices)
        self.assertEqual(c.get("/", follow_redirects=False).status_code, 200, "máy có PIN được vào trang chính")
        fresh = TestClient(cs.app)
        self.assertEqual(fresh.post("/api/login", json={"machine": "bo-laptop-vy", "pin": "2468"}).status_code, 200)

    def test_trung_ten(self):
        c1, _ = self.legacy_auto()
        c1.post("/api/device/setup", json={"name": "bo-trung", "pin": "1111"})
        c2, _ = self.legacy_auto()
        self.assertEqual(c2.post("/api/device/setup", json={"name": "bo-trung", "pin": "2222"}).status_code, 409)

    def test_pin_qua_ngan(self):
        c, _ = self.legacy_auto()
        self.assertEqual(c.post("/api/device/setup", json={"pin": "12"}).status_code, 400)

    def test_may_co_tai_khoan_khong_dat_pin(self):
        c, _ = self.open_new()
        self.assertEqual(c.post("/api/device/setup", json={"pin": "9999"}).status_code, 409)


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
        self.assertEqual(phone.get("/", follow_redirects=False).status_code, 200)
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


class TestUngDung(unittest.TestCase):
    def test_manifest_va_service_worker(self):
        c = TestClient(cs.app)
        m = c.get("/manifest.webmanifest")
        self.assertEqual(m.status_code, 200)
        self.assertIn("manifest+json", m.headers["content-type"])
        data = m.json()
        self.assertEqual(data["display"], "standalone")
        self.assertTrue(any(i["purpose"] == "maskable" for i in data["icons"]))
        for icon in data["icons"]:
            self.assertEqual(c.get(icon["src"]).status_code, 200, icon["src"])
        sw = c.get("/sw.js")
        self.assertEqual(sw.status_code, 200)
        self.assertEqual(sw.headers["service-worker-allowed"], "/")
        handler = sw.text.split("addEventListener('fetch'")[1]
        self.assertNotIn("/api/", handler, "service worker không lưu đệm API (số liệu phải mới)")

    def test_assetlinks_cho_apk(self):
        r = TestClient(cs.app).get("/.well-known/assetlinks.json")
        self.assertEqual(r.status_code, 200)
        t = r.json()[0]["target"]
        self.assertEqual(t["package_name"], "com.postureguard.ai")
        self.assertTrue(all(re.fullmatch(r"([0-9A-F]{2}:){31}[0-9A-F]{2}", f) for f in t["sha256_cert_fingerprints"]))
        gradle = open(os.path.join(ROOT, "android", "app", "build.gradle"), encoding="utf8").read()
        self.assertIn('"com.postureguard.ai"', gradle, "gói APK phải trùng assetlinks")

    def test_giao_dien(self):
        import dashboard_html as d
        for key in ('rel="manifest"', "viewport-fit=cover", "safe-area-inset-bottom", "pgInstall", "changePassword",
                    "tab-ind", "touchmove", "acctMake", "PGTts", "PGApp.saveFile", "openDevicePanel", "createLinkCode", "qrcode-generator/1.4.4"):
            self.assertIn(key, d.DASHBOARD_HTML, key)
        for key in ("/api/register", "/api/account/login", "/api/link/use", 'rel="manifest"', "new-password"):
            self.assertIn(key, d.LOGIN_HTML, key)


if __name__ == "__main__":
    unittest.main()
