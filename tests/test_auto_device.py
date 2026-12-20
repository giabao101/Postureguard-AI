"""
Kiểm thử TÀI KHOẢN + máy: phải đăng nhập mới vào trang chính, đăng ký tạo máy "may-xxxx" (mã cho ESP32),
mật khẩu lưu dạng băm, đổi mật khẩu thì phiên cũ hết hạn, máy tự nhận cũ đăng ký giữ nguyên mã máy,
khôi phục sau khi Render khởi động lại, LINK XEM (chia sẻ chỉ xem, dùng tới khi tắt), đã bỏ PIN + mã liên kết,
ứng dụng cài đặt (PWA).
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
        """Trình duyệt còn cookie của 'máy tự nhận' kiểu cũ (chưa có tài khoản)."""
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

    def test_phien_pin_cu_phai_dang_nhap_lai(self):
        """Cookie PIN của bản cũ (dấu = băm PIN) không còn mở được máy — kể cả máy vừa được ESP32 tạo lại."""
        did, cid, exp, ph = "bo-pin-cu", "c" * 20, int(time.time()) + 999, "ab" * 32
        c = TestClient(cs.app)
        c.cookies.set(cs.COOKIE, f"{did}|{cid}|{exp}|{ph}|{cs._sign(did, cid, exp, ph)}")
        self.assertEqual(c.get("/api/me").status_code, 401)
        self.assertEqual(c.get("/", follow_redirects=False).headers["location"], "/login")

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

    def test_da_bo_pin_va_ma_lien_ket(self):
        c, me = self.open_new()
        for path, body in (("/api/login", {"machine": me["id"], "pin": "1234", "create": True}),
                           ("/api/link/create", {}), ("/api/link/use", {"code": "123456"}),
                           ("/api/device/setup", {"pin": "2468"})):
            self.assertEqual(TestClient(cs.app).post(path, json=body).status_code, 404, path)
            self.assertEqual(c.post(path, json=body).status_code, 404, path)
        self.assertEqual(c.get("/?link=123456", follow_redirects=False).status_code, 200, "?link= cũ bị bỏ qua")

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

    def test_don_may_khong_hoat_dong(self):
        _, did = self.legacy_auto()
        cs._purge_idle_auto(now=time.time() + cs.AUTO_IDLE_PURGE + 10)
        self.assertNotIn(did, cs.devices)

    def test_may_chua_co_tai_khoan_khong_chia_se_duoc(self):
        c, _ = self.legacy_auto()
        r = c.post("/api/share", json={"enable": True})
        self.assertEqual(r.status_code, 400)
        self.assertIn("tài khoản", r.json()["error"])


class TestLinkXem(Base):
    def share(self, owner, **body):
        r = owner.post("/api/share", json={"enable": True, **body})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["url"]

    def open_link(self, url):
        viewer = TestClient(cs.app)
        r = viewer.get(url.split("testserver", 1)[-1], follow_redirects=False)
        return viewer, r

    def test_tao_link_va_xem(self):
        owner, me = self.open_new()
        self.assertFalse(owner.get("/api/share").json()["enabled"])
        url = self.share(owner)
        self.assertRegex(url, r"/xem/[A-Za-z0-9_-]{20,}$")
        viewer, r = self.open_link(url)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/"))
        vme = viewer.get("/api/me").json()
        self.assertEqual(vme["id"], me["id"])
        self.assertTrue(vme["viewer"])
        self.assertFalse(vme["camera_owner"])
        self.assertTrue(vme["client_id"].startswith("xem-"))
        self.assertEqual(viewer.get("/", follow_redirects=False).status_code, 200, "người xem vào thẳng trang chính")
        self.assertEqual(viewer.get("/api/stats").status_code, 200)
        self.assertTrue(owner.get("/api/me").json()["camera_owner"], "chủ máy vẫn giữ camera")
        self.assertFalse(owner.get("/api/me").json()["viewer"])

    def test_link_co_dinh(self):
        owner, _ = self.open_new()
        url = self.share(owner)
        self.assertEqual(self.share(owner), url, "bấm lại vẫn là link cũ")
        self.assertEqual(owner.get("/api/share").json()["url"], url)
        for _ in range(3):                                   # nhiều người mở, link không bị dùng hết
            viewer, r = self.open_link(url)
            self.assertEqual(viewer.get("/api/me").status_code, 200)

    def test_nguoi_xem_khong_dieu_khien_duoc(self):
        owner, _ = self.open_new()
        viewer, _ = self.open_link(self.share(owner))
        for path, body in (("/api/camera/on", {}), ("/api/camera/off", {}), ("/api/camera/claim", {}),
                           ("/api/mode", {"mode": "hardware"}), ("/api/settings", {"too_close_ratio": 0.9}),
                           ("/api/timer/start", {"minutes": 5}), ("/api/calibrate", {}), ("/api/chat", {"message": "hi"}),
                           ("/api/browser/pose", {"kp": [], "w": 640, "h": 480}), ("/api/voice/toggle", {}),
                           ("/api/share", {"enable": False}), ("/api/account/password", {"old": PW, "new": PW + "x"})):
            r = viewer.post(path, json=body)
            self.assertEqual(r.status_code, 403, path)
            self.assertTrue(r.json()["viewer"], path)
        self.assertEqual(viewer.get("/api/share").status_code, 403, "người xem không thấy / đổi được link")
        self.assertTrue(owner.get("/api/share").json()["enabled"], "link vẫn bật")
        self.assertEqual(viewer.post("/api/logout").status_code, 200, "thoát chế độ xem được")
        self.assertEqual(viewer.get("/api/me").status_code, 401)

    def test_tat_chia_se(self):
        owner, _ = self.open_new()
        url = self.share(owner)
        viewer, _ = self.open_link(url)
        r = owner.post("/api/share", json={"enable": False})
        self.assertFalse(r.json()["enabled"])
        self.assertEqual(viewer.get("/api/me").status_code, 401, "người đang xem bị đăng xuất")
        self.assertEqual(viewer.get("/", follow_redirects=False).headers["location"], "/login")
        _, r = self.open_link(url)
        self.assertEqual(r.headers["location"], "/login?err=share")

    def test_doi_link(self):
        owner, me = self.open_new()
        old = self.share(owner)
        viewer, _ = self.open_link(old)
        new = self.share(owner, new=True)
        self.assertNotEqual(new, old)
        self.assertEqual(viewer.get("/api/me").status_code, 401, "link cũ hết hiệu lực")
        self.assertEqual(self.open_link(old)[1].headers["location"], "/login?err=share")
        v2, r = self.open_link(new)
        self.assertEqual(v2.get("/api/me").json()["id"], me["id"])

    def test_render_khoi_dong_lai(self):
        owner, me = self.open_new()
        viewer, _ = self.open_link(self.share(owner))
        with cs.lock:
            del cs.devices[me["id"]]
        vme = viewer.get("/api/me").json()                 # người xem tới trước chủ máy
        self.assertEqual(vme["id"], me["id"])
        self.assertTrue(vme["viewer"])
        self.assertIsNone(cs.devices[me["id"]].cam_owner, "người xem không bao giờ giữ camera")
        self.assertEqual(owner.get("/api/me").json()["id"], me["id"], "chủ máy khôi phục bình thường")
        owner.post("/api/share", json={"enable": False})
        with cs.lock:
            del cs.devices[me["id"]]
        self.assertEqual(viewer.get("/api/me").status_code, 401, "tắt link rồi khởi động lại cũng không vào được")

    def test_chu_may_mo_link_cua_minh_van_la_chu(self):
        owner, _ = self.open_new()
        url = self.share(owner)
        owner.get(url.split("testserver", 1)[-1], follow_redirects=False)
        me = owner.get("/api/me").json()
        self.assertFalse(me["viewer"])
        self.assertTrue(me["camera_owner"])

    def test_link_sai_va_chong_do(self):
        owner, _ = self.open_new()
        url = self.share(owner)
        c = TestClient(cs.app)
        for i in range(cs.MAX_FAIL_PER_IP):
            r = c.get(f"/xem/{'a' * 21}{i}", follow_redirects=False)
            self.assertEqual(r.headers["location"], "/login?err=share")
        r = c.get(url.split("testserver", 1)[-1], follow_redirects=False)
        self.assertEqual(r.headers["location"], "/login?err=share", "dò quá nhiều → link đúng cũng tạm khoá")

    def test_phien_xem_khong_gia_mao_bang_dau_khac(self):
        owner, me = self.open_new()
        self.share(owner)
        did, cid, exp = me["id"], "xem-" + "q" * 16, int(time.time()) + 999
        for ph in (cs.auto_marker(did), cs.devices[did].effective_pin_hash, "0" * 64):   # dấu máy tự nhận / chủ máy / bừa
            c = TestClient(cs.app)
            c.cookies.set(cs.COOKIE, f"{did}|{cid}|{exp}|{ph}|{cs._sign(did, cid, exp, ph)}")
            self.assertEqual(c.get("/api/me").status_code, 401)

    def test_nguoi_xem_dang_ky_tai_khoan_rieng(self):
        owner, me = self.open_new()
        viewer, _ = self.open_link(self.share(owner))
        r = viewer.post("/api/register", json={"username": uname(), "password": PW})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotEqual(r.json()["device"]["id"], me["id"], "không chiếm máy đang xem")
        self.assertFalse(viewer.get("/api/me").json()["viewer"])
        self.assertEqual(cs.devices[me["id"]].account, owner.get("/api/me").json()["account"])

    def test_client_id_xem_khong_tu_dat_duoc(self):
        name = uname()
        self.open_new(name)
        c = TestClient(cs.app)
        r = c.post("/api/account/login", json={"username": name, "password": PW, "client_id": "xem-abcdefghij"})
        self.assertFalse(r.json()["client_id"].startswith("xem-"))
        self.assertFalse(c.get("/api/me").json()["viewer"])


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
                    "tab-ind", "touchmove", "acctMake", "PGTts", "PGApp.saveFile", "openDevicePanel", "setShare", "qrcode-generator/1.4.4", "pg-viewer", "viewBanner"):
            self.assertIn(key, d.DASHBOARD_HTML, key)
        for key in ("/api/register", "/api/account/login", 'rel="manifest"', "new-password", "err')==='share'"):
            self.assertIn(key, d.LOGIN_HTML, key)
        for gone in ("/api/login'", "/api/link/", "/api/device/setup", "createLinkCode", "saveDevicePin", "dpPinSec", "PIN"):
            self.assertNotIn(gone, d.LOGIN_HTML + d.DASHBOARD_HTML, gone)


if __name__ == "__main__":
    unittest.main()
