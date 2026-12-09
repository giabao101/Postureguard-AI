"""Kiểm thử cảnh báo theo điểm (posture_messages): giữ < 80 trong 3 giây → nhắc MỘT lần, câu có hướng
trái/phải, câu động viên khi ngồi tốt lại, chống nhiễu quanh ngưỡng, không nhắc khi vắng người /
đang hiệu chuẩn / chế độ thủ công, và tích hợp với CameraFSM (mỗi đợt chỉ bíp / đọc một lần).
Chạy OFFLINE, chỉ cần Python thuần."""

import os
import random
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import posture_messages as pm  # noqa: E402
from camera_fsm import CameraFSM, State  # noqa: E402

STEP = 0.1          # 10 khung / giây


# Các test logic dưới đây viết cho mốc "giữ 3 giây" → cố định alert_hold_sec=3 (mặc định thật giờ là 15 s,
# có giai đoạn "cần chú ý" từ 5 s — xem TestThoiGianDuyTri).
def make(**settings):
    settings.setdefault("alert_hold_sec", 3.0)
    return pm.WarningTracker(dict(settings), clock=lambda: 0.0, rng=random.Random(1))


def feed(tr, score, t0, t1, step=STEP, metrics=None, alerts=None, **kw):
    """Gửi điểm `score` (số hoặc hàm t → điểm) từ t0 tới TRƯỚC t1; trả về danh sách sự kiện."""
    out, n = [], int(round((t1 - t0) / step))
    for i in range(n):
        t = round(t0 + i * step, 4)
        s = score(t) if callable(score) else score
        ev = tr.update(s, metrics, alerts, now=t, camera_age=100.0, **kw)
        if ev:
            out.append(ev)
    return out


def warmed(**settings):
    """Tracker đã qua 3 giây hiệu chuẩn (người ngồi tốt), đồng hồ ở t = 3,0."""
    tr = make(**settings)
    assert feed(tr, 95, 0.0, 3.0) == []
    return tr


def kinds(evs):
    return [e["kind"] for e in evs]


class TestGiuBaGiay(unittest.TestCase):
    def test_75_trong_2_9s_khong_nhac_3_1s_nhac_dung_1_lan(self):
        tr = warmed()
        self.assertEqual(feed(tr, 75, 3.0, 5.9), [])                  # 2,9 giây
        tr = warmed()
        evs = feed(tr, 75, 3.0, 6.1)                                  # 3,1 giây
        self.assertEqual(kinds(evs), ["warning"])
        self.assertTrue(evs[0]["text"])

    def test_ca_dot_chi_nhac_mot_lan(self):
        tr = warmed()
        self.assertEqual(kinds(feed(tr, 70, 3.0, 25.0)), ["warning"])  # 22 giây vẫn sai: chưa tới 30 s

    def test_van_sai_sau_30s_thi_nhac_lai(self):
        tr = warmed()
        evs = feed(tr, 70, 3.0, 40.0)
        self.assertEqual(kinds(evs), ["warning", "warning"])
        self.assertFalse(evs[0]["repeat"])
        self.assertTrue(evs[1]["repeat"])
        self.assertGreaterEqual(evs[1]["ts"] - evs[0]["ts"], 30.0)

    def test_nguong_va_thoi_gian_doc_tu_settings(self):
        tr = warmed(alert_score_threshold=60, alert_hold_sec=5)
        self.assertEqual(feed(tr, 70, 3.0, 20.0), [])                  # 70 ≥ ngưỡng 60
        tr = warmed(alert_score_threshold=60, alert_hold_sec=5)
        self.assertEqual(feed(tr, 50, 3.0, 7.9), [])                   # chưa đủ 5 giây
        self.assertEqual(kinds(feed(tr, 50, 7.9, 8.2)), ["warning"])


class TestChongNhieu(unittest.TestCase):
    def test_dao_dong_78_82_nhanh(self):
        tr = warmed()
        self.assertEqual(feed(tr, lambda t: 78 if int(round(t / STEP)) % 2 else 82, 3.0, 63.0), [])

    def test_dao_dong_78_82_moi_0_25s(self):
        tr = warmed()
        evs = feed(tr, lambda t: 78 if int(t / 0.25) % 2 else 82, 3.0, 63.0, step=0.05)
        self.assertEqual(evs, [])

    def test_nhieu_ngau_nhien_quanh_nguong(self):
        rnd = random.Random(7)
        tr = warmed()
        evs = feed(tr, lambda t: 80 + rnd.uniform(-2, 2), 3.0, 123.0)
        self.assertLessEqual(len(evs), 1)                              # không bắn liên tục


class TestCauNoi(unittest.TestCase):
    def _text(self, code, key, val):
        return pm.build_message({key: val}, [code], 60)["text"]

    def test_nghieng_dau_trai_phai(self):
        self.assertIn("nghiêng đầu sang trái", self._text("HEAD_TILT", "head_tilt_signed_deg", 18))
        self.assertIn("nghiêng đầu sang phải", self._text("HEAD_TILT", "head_tilt_signed_deg", -18))

    def test_tung_bo_phan_trai_phai(self):
        cases = [("SHOULDER_TILT", "shoulder_tilt_signed_deg", "Vai bạn đang lệch sang"),
                 ("TRUNK_LEAN", "trunk_lean_signed_deg", "nghiêng người sang"),
                 ("HIP_TILT", "hip_tilt_signed_deg", "Hông bạn đang lệch sang")]
        for code, key, head in cases:
            with self.subTest(code=code):
                self.assertIn(head + " trái", self._text(code, key, 15))
                self.assertIn(head + " phải", self._text(code, key, -15))

    def test_cau_mau_dung_noi_dung(self):
        self.assertEqual(pm.build_message({}, ["HUNCHED_BACK"], 50)["text"],
                         "Bạn đang gù lưng, ngồi thẳng lên và thả lỏng vai nhé.")
        self.assertEqual(pm.build_message({}, ["TOO_CLOSE"], 60)["text"],
                         "Bạn đang ngồi quá gần màn hình, lùi ra xa một chút nhé.")
        self.assertEqual(pm.build_message({}, ["LYING_ON_DESK"], 10)["text"],
                         "Bạn đang gục đầu trên bàn, ngồi dậy vươn vai nhé.")
        self.assertIn("duỗi quá xa", pm.build_message({}, ["ARM_OVEREXTEND"], 85)["text"])
        self.assertIn("gập quá nhiều", pm.build_message({}, ["ARM_OVERBENT"], 85)["text"])

    def test_nhieu_loi_doc_loi_chinh_va_mot_loi_phu(self):
        m = pm.build_message({"trunk_lean_signed_deg": 20, "head_tilt_signed_deg": -16},
                             ["TRUNK_LEAN", "HEAD_TILT", "HUNCHED_BACK"], 30)
        self.assertEqual(m["code"], "HUNCHED_BACK")
        self.assertTrue(m["text"].startswith("Bạn đang gù lưng và nghiêng người sang trái"))
        self.assertNotIn("đầu", m["text"])                              # chỉ 1 lỗi phụ

    def test_khong_co_ma_loi_thi_cau_chung(self):
        m = pm.build_message({}, [], 75)
        self.assertEqual(m["code"], "GENERIC")
        self.assertEqual(m["text"], pm.GENERIC_TEXT)
        self.assertTrue(m["speech"].strip())
        tr = warmed()
        evs = feed(tr, 75, 3.0, 6.2)                                   # điểm thấp, không có mã lỗi
        self.assertEqual(evs[0]["text"], pm.GENERIC_TEXT)

    def test_moi_cau_toi_da_18_tu_va_ban_doc_khong_ky_tu_la(self):
        metrics_list = [{k: v for k in ("head_tilt_signed_deg", "shoulder_tilt_signed_deg",
                                        "trunk_lean_signed_deg", "hip_tilt_signed_deg")} for v in (15, -15)]
        codes = list(pm.PRIORITY)
        msgs = [pm.build_message({}, [], 70)] + [pm.encourage_message(random.Random(i)) for i in range(5)]
        for m in metrics_list:
            for a in codes:
                msgs.append(pm.build_message(m, [a], 60))
                for b in codes:
                    if a != b:
                        msgs.append(pm.build_message(m, [a, b], 40))
        for msg in msgs:
            with self.subTest(text=msg["text"]):
                self.assertLessEqual(len(msg["text"].split()), 18)
                self.assertRegex(msg["speech"], r"^[\w\s,.!?]+$")

    def test_goc_nho_khong_doan_huong(self):
        self.assertEqual(pm.build_message({"head_tilt_signed_deg": 0.5}, ["HEAD_TILT"], 60)["text"],
                         "Bạn đang nghiêng đầu, giữ đầu thẳng lại nhé.")


class TestDongVien(unittest.TestCase):
    def test_tot_3s_sau_canh_bao_thi_dong_vien_mot_lan_va_nhac_lai_duoc(self):
        tr = warmed()
        self.assertEqual(kinds(feed(tr, 70, 3.0, 7.0)), ["warning"])
        self.assertTrue(tr.snapshot()["warning_active"])
        self.assertEqual(feed(tr, 95, 7.0, 9.9), [])                   # tốt 2,9 giây: chưa
        evs = feed(tr, 95, 9.9, 10.3)
        self.assertEqual(kinds(evs), ["encourage"])
        self.assertIn(evs[0]["text"], pm.ENCOURAGE_TEXTS)
        self.assertFalse(tr.snapshot()["warning_active"])
        self.assertEqual(feed(tr, 95, 10.3, 30.0), [])                  # vẫn tốt: không lặp
        self.assertEqual(kinds(feed(tr, 65, 30.0, 34.0)), ["warning"])  # đợt mới
        self.assertEqual(kinds(feed(tr, 92, 34.0, 38.0)), ["encourage"])

    def test_chua_tung_canh_bao_thi_khong_dong_vien(self):
        tr = warmed()
        self.assertEqual(feed(tr, 95, 3.0, 30.0), [])


class TestKhongCanhBao(unittest.TestCase):
    def test_vang_nguoi(self):
        tr = warmed()
        self.assertEqual(feed(tr, 40, 3.0, 20.0, person=False), [])

    def test_ba_giay_hieu_chuan_dau(self):
        tr = make(alert_hold_sec=1.0)
        self.assertEqual(feed(tr, 50, 0.0, 2.9), [])                   # đủ giữ 1 s nhưng còn hiệu chuẩn
        self.assertEqual(kinds(feed(tr, 50, 2.9, 3.2)), ["warning"])   # hết 3 s đầu → nhắc ngay
        tr = make()
        self.assertEqual(feed(tr, 50, 0.0, 2.9), [])
        self.assertEqual(kinds(feed(tr, 50, 2.9, 3.2)), ["warning"])   # ngồi sai từ đầu: giữ tính từ 0

    def test_camera_vua_bat(self):
        tr = make()
        evs = [tr.update(40, now=t / 10, camera_age=t / 10) for t in range(0, 19)]
        self.assertFalse(any(evs))

    def test_che_do_thu_cong(self):
        """Mặc định nhắc cả khi thủ công (bấm "Bật Camera" là sang thủ công); tắt được bằng cài đặt."""
        tr = warmed()
        self.assertEqual(kinds(feed(tr, 50, 3.0, 7.0, manual=True)), ["warning"])
        tr = warmed(alert_in_manual=0)
        self.assertEqual(feed(tr, 50, 3.0, 20.0, manual=True), [])


class TestTichHopFSM(unittest.TestCase):
    """Cảnh báo đi qua CameraFSM: cùng đường với alert cũ, mỗi đợt chỉ một lần bíp / đọc."""

    def _fsm(self, manual=False, **settings):
        settings.setdefault("alert_hold_sec", 3.0)          # mốc cũ: warning 3 s, alert FSM 5 s
        settings.setdefault("required_duration", 5.0)
        fsm = CameraFSM(settings=dict(settings), log=lambda *a: None, clock=lambda: 0.0)
        fsm.camera_on_request(now=0.0)          # bật cam bằng tay → thủ công (ngữ nghĩa cũ)
        fsm.set_manual(manual)
        return fsm

    def _run(self, fsm, score, t0, t1, is_bad, alerts=("HEAD_TILT",), metrics=None):
        acts = []
        n = int(round((t1 - t0) / STEP))
        for i in range(n):
            t = round(t0 + i * STEP, 4)
            acts += fsm.on_frame(is_bad, True, list(alerts), "lỗi", now=t, score=score,
                                 metrics=metrics or {"head_tilt_signed_deg": 20})
        return acts

    def test_trong_mot_dot_chi_bip_doc_mot_lan(self):
        """Thủ công + 'nhắc cả khi thủ công': warning (3 s) nhắc trước, alert cũ (5 s) chạy nhưng im lặng."""
        from browser_engine import is_alert
        fsm = self._fsm(manual=True, alert_in_manual=1)
        self._run(fsm, 95, 0.0, 3.5, False, alerts=())                 # hiệu chuẩn, ngồi tốt
        acts = self._run(fsm, 40, 3.5, 15.0, True)                     # sai nặng 11,5 giây
        spoken = [a for a in acts if is_alert(a)]                      # = số lần bíp + đọc
        self.assertEqual([a.kind for a in spoken], ["warning"])
        self.assertIn("nghiêng đầu sang trái", spoken[0].message["text"])
        quiet = [a for a in acts if a.kind == "alert"]
        self.assertTrue(quiet and all(a.quiet for a in quiet))         # alert cũ vẫn chạy nhưng im lặng
        self.assertEqual(fsm.state, State.COOLDOWN)                     # ngữ nghĩa trạng thái không đổi

    def test_tu_dong_sai_ngay_tu_dau_van_chi_mot_lan(self):
        """Tự động, cam bật khi đã ngồi sai: warning ở giây thứ 3, alert cũ (giây 5) chạy nhưng im lặng."""
        from browser_engine import is_alert
        fsm = self._fsm()
        acts = self._run(fsm, 40, 0.0, 20.0, True)
        spoken = [a for a in acts if is_alert(a)]
        self.assertEqual([a.kind for a in spoken], ["warning"])
        self.assertIn("nghiêng đầu sang trái", spoken[0].message["text"])
        self.assertTrue(any(a.kind == "alert" and a.quiet for a in acts))

    def test_loi_nhe_giu_camera_toi_khi_nhac(self):
        """Điểm 65 (FSM coi là không xấu): trước đây cam tắt sau 3 s, giờ còn bật để nhắc rồi mới tắt khi tốt."""
        fsm = self._fsm()
        acts = self._run(fsm, 65, 0.0, 8.0, False)
        self.assertEqual([a.kind for a in acts if a.kind == "warning"], ["warning"])
        self.assertNotEqual(fsm.state, State.IDLE)
        acts = self._run(fsm, 95, 8.0, 14.0, False, alerts=())
        self.assertEqual([a.kind for a in acts if a.kind in ("encourage", "camera_off")], ["encourage", "camera_off"])
        self.assertEqual(fsm.state, State.IDLE)

    def test_tat_cam_khi_da_tot_thi_noi_cau_dong_vien(self):
        fsm = self._fsm()
        self._run(fsm, 40, 0.0, 8.0, True)                             # nhắc ở giây thứ 5
        acts = self._run(fsm, 95, 8.0, 25.0, False, alerts=())
        self.assertEqual([a.kind for a in acts if a.kind in ("encourage", "warning")], ["encourage"])
        self.assertEqual(fsm.state, State.IDLE)                         # tốt ổn định → tắt cam như cũ

    def test_ben_goi_kieu_cu_khong_doi(self):
        fsm = self._fsm()
        acts = []
        for i in range(120):
            acts += fsm.on_frame(True, True, ["HEAD_TILT"], "lỗi", now=i * STEP)
        self.assertEqual([a.kind for a in acts if a.kind in ("alert", "warning")], ["alert"])
        self.assertFalse(acts[-1].quiet if acts else False)

    def test_snapshot_va_settings_co_khoa_moi(self):
        from browser_engine import BrowserEngine, DEFAULT_SETTINGS
        for k in pm.WARNING_DEFAULTS:
            self.assertIn(k, DEFAULT_SETTINGS)
        s = BrowserEngine(log=lambda *a: None).snapshot()
        for k in ("alert_text", "alert_code", "warning_active", "total_alerts", "last_metrics"):
            self.assertIn(k, s)


class TestDauCuoi(unittest.TestCase):
    """Keypoint THẬT → posture_algorithms chấm điểm → BrowserEngine/CameraFSM → câu nói đúng hướng."""

    def _run(self, head_deg, seconds=21.0):
        from browser_engine import BrowserEngine, is_alert
        from test_pose_algorithms import HEAD, W, H, good_person, rotate
        clock = {"t": 0.0}
        eng = BrowserEngine(log=lambda *a: None, clock=lambda: clock["t"])
        eng.camera_on()
        eng.set_manual(False)
        base = good_person()
        kp = rotate(base, head_deg, base[5, :2] * 0.5 + base[6, :2] * 0.5, HEAD)   # nghiêng đầu quanh giữa vai
        spoken = []
        for i in range(int(seconds * 10)):
            clock["t"] = i * 0.1
            _, acts = eng.process_pose(kp, W, H, now=clock["t"])
            spoken += [a for a in acts if is_alert(a) or a.kind == "encourage"]
        return eng, spoken

    def test_nghieng_dau_trai_phai_tu_keypoint(self):
        for deg, side in ((25, "trái"), (-25, "phải")):
            with self.subTest(deg=deg):
                eng, spoken = self._run(deg)
                self.assertEqual(len(spoken), 1)                           # một lần cho cả đợt
                self.assertIn(f"nghiêng đầu sang {side}", spoken[0].message["text"])
                snap = eng.snapshot()
                self.assertTrue(snap["warning_active"])
                self.assertIn(f"sang {side}", snap["alert_text"])
                self.assertEqual(snap["total_alerts"], 1)


class TestNoiDayDu(unittest.TestCase):
    """Mọi nơi chấm điểm đều gọi cùng WarningTracker (qua CameraFSM) và có ngưỡng trong settings."""

    def _src(self, name):
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            return f.read()

    def test_edge_va_app_hybrid_truyen_diem(self):
        for name in ("edge_client.py", "app_hybrid.py", "browser_engine.py"):
            with self.subTest(file=name):
                src = self._src(name)
                self.assertRegex(src, r"on_frame\([^)]*score=")
                self.assertIn("WARNING_DEFAULTS", src)
                self.assertIn("warnings.snapshot()", src)

    def test_config_va_env_example(self):
        cfg, env = self._src("config.py"), self._src(".env.example")
        for key in ("ALERT_SCORE_THRESHOLD", "ATTENTION_SEC", "ALERT_HOLD_SEC", "GOOD_CONFIRM_SEC",
                    "ALERT_REPEAT_COOLDOWN_SEC"):
            with self.subTest(key=key):
                self.assertIn(key, cfg)
                self.assertRegex(env, rf"(?m)^{key}=")
        self.assertEqual(pm.WARNING_DEFAULTS["alert_score_threshold"], 80.0)
        self.assertEqual(pm.WARNING_DEFAULTS["attention_sec"], 5.0)
        self.assertEqual(pm.WARNING_DEFAULTS["alert_hold_sec"], 15.0)

    def test_dashboard_co_slider_va_banner(self):
        from dashboard_html import DASHBOARD_HTML as h
        for needle in ('id="sl-as"', 'id="sl-at"', 'id="sl-ah"', "alert_score_threshold:", "attention_sec:",
                       "alert_hold_sec:", "d.warning_active", "d.alert_text", "d.posture_stage", "_onPostureEvent"):
            with self.subTest(needle=needle):
                self.assertIn(needle, h)
        self.assertTrue(re.search(r"Ngưỡng cảnh báo \(điểm\)", h))
        self.assertTrue(re.search(r"Cần chú ý sau \(giây\)", h))
        self.assertTrue(re.search(r"Cảnh báo sau \(giây\)", h))


class TestSaiTuTheBaGiayLaDoc(unittest.TestCase):
    """Màn hình đã báo "Sai tư thế" (có lỗi chính) nhưng điểm 82–88 ≥ 80 → trước đây không đọc gì.
    Giờ: lỗi tư thế chính giữ 3 giây → đọc cảnh báo, kể cả khi điểm chưa xuống dưới 80."""

    M = {"head_tilt_signed_deg": -16}

    def test_loi_chinh_diem_cao_van_nhac_sau_3s(self):
        tr = warmed()
        self.assertEqual(feed(tr, 85, 3.0, 5.9, metrics=self.M, alerts=["HEAD_TILT"]), [])
        tr = warmed()
        evs = feed(tr, 85, 3.0, 6.1, metrics=self.M, alerts=["HEAD_TILT"])
        self.assertEqual(kinds(evs), ["warning"])
        self.assertIn("nghiêng đầu sang phải", evs[0]["text"])

    def test_loi_tay_khong_tu_nhac(self):
        tr = warmed()
        self.assertEqual(feed(tr, 91, 3.0, 20.0, alerts=["ARM_OVERBENT"]), [])

    def test_loi_chop_nhay_khong_nhac(self):
        """Lỗi chỉ xuất hiện 1/3 số khung (nhiễu) → không đủ 60% → không nhắc."""
        tr = warmed()
        evs = []
        for i in range(150):
            t = round(3.0 + i * STEP, 4)
            ev = tr.update(88, self.M, ["HEAD_TILT"] if i % 3 == 0 else [], now=t, camera_age=100.0)
            if ev:
                evs.append(ev)
        self.assertEqual(evs, [])

    def test_tat_duoc_bang_cai_dat(self):
        tr = warmed(alert_on_error=0)
        self.assertEqual(feed(tr, 85, 3.0, 10.0, metrics=self.M, alerts=["HEAD_TILT"]), [])

    def test_ngoi_dung_lai_thi_dong_vien(self):
        tr = warmed()
        evs = feed(tr, 85, 3.0, 6.5, metrics=self.M, alerts=["HEAD_TILT"])
        evs += feed(tr, 95, 6.5, 10.0, alerts=[])
        self.assertEqual(kinds(evs), ["warning", "encourage"])


class TestDoiKieuSai(unittest.TestCase):
    """Nghiêng phải đã được nhắc, chuyển sang nghiêng trái (chưa ngồi đúng lại) → nhắc câu mới đúng hướng."""

    def test_nghieng_phai_roi_trai_nhac_hai_cau(self):
        tr = warmed()
        right = {"trunk_lean_signed_deg": -14}
        left = {"trunk_lean_signed_deg": 14}
        evs = feed(tr, 72, 3.0, 7.0, metrics=right, alerts=["TRUNK_LEAN"])
        self.assertEqual(kinds(evs), ["warning"])
        self.assertIn("nghiêng người sang phải", evs[0]["text"])
        self.assertEqual(feed(tr, 72, 7.0, 9.9, metrics=left, alerts=["TRUNK_LEAN"]), [])   # chưa đủ 3 s
        evs = feed(tr, 72, 9.9, 10.5, metrics=left, alerts=["TRUNK_LEAN"])
        self.assertEqual(kinds(evs), ["warning"])
        self.assertIn("nghiêng người sang trái", evs[0]["text"])

    def test_cung_kieu_khong_nhac_lai_som(self):
        tr = warmed()
        m = {"trunk_lean_signed_deg": 14}
        self.assertEqual(kinds(feed(tr, 72, 3.0, 25.0, metrics=m, alerts=["TRUNK_LEAN"])), ["warning"])

    def test_kieu_doi_chop_nhay_khong_nhac(self):
        """Hướng đổi qua lại mỗi giây (nhiễu) → không kiểu nào giữ đủ 3 s → không nhắc thêm."""
        tr = warmed()
        evs = feed(tr, 72, 3.0, 7.0, metrics={"trunk_lean_signed_deg": -14}, alerts=["TRUNK_LEAN"])
        for k in range(8):
            m = {"trunk_lean_signed_deg": 14 if k % 2 == 0 else -14}
            evs += feed(tr, 72, 7.0 + k, 8.0 + k, metrics=m, alerts=["TRUNK_LEAN"])
        self.assertEqual(kinds(evs), ["warning"])


class TestDauCuoiDienThoai(unittest.TestCase):
    """Như điện thoại thật: khớp gửi lên BrowserEngine 5 lần/giây, không thấy hông. Ngồi thẳng (hiệu chuẩn)
    → nghiêng TRÁI 12° → phải nhắc "sang trái"; rồi nghiêng PHẢI 12° → nhắc câu mới "sang phải"."""

    def test_nghieng_trai_roi_phai_deu_duoc_nhac(self):
        from browser_engine import BrowserEngine
        from tests_helpers_pose import good_person, rotate, UPPER, no_hips
        eng = BrowserEngine(log=lambda *a: None, clock=lambda: 0.0)
        eng.camera_on()
        spoken = []

        def run(deg, t0, t1):
            t = t0
            while t < t1:
                kp = no_hips(rotate(good_person(), deg, (320, 560), UPPER))
                _, acts = eng.process_pose(kp, 640, 480, now=t)
                spoken.extend(a for a in acts if a.kind == "warning")
                t = round(t + 0.2, 3)

        run(0, 0.0, 5.0)
        self.assertTrue(eng.calibrator.done)
        self.assertEqual(spoken, [])
        run(12, 5.0, 22.0)                                  # sai > 15 s mới nhắc
        self.assertEqual(len(spoken), 1)
        self.assertIn("sang trái", spoken[0].message["text"])
        run(-12, 22.0, 29.0)                                # đợt đã cảnh báo: đổi kiểu giữ 5 s → câu mới
        self.assertEqual(len(spoken), 2)
        self.assertIn("sang phải", spoken[1].message["text"])


class TestHieuChuanLai(unittest.TestCase):
    """Đổi máy / đổi chỗ đặt camera: vắng người ≥ 8 s hoặc bật lại camera → hiệu chuẩn lại."""

    def test_vang_lau_thi_quen_hieu_chuan(self):
        from browser_engine import BrowserEngine
        eng = BrowserEngine(log=lambda *a: None, clock=lambda: 0.0)
        eng.calibrator.baseline.shoulder_ratio = 0.3          # giả như đã hiệu chuẩn
        eng.process_pose(None, 640, 480, now=1.0)
        eng.process_pose(None, 640, 480, now=5.0)
        self.assertTrue(eng.calibrator.done, "vắng 4 s: giữ hiệu chuẩn")
        eng.process_pose(None, 640, 480, now=9.5)
        self.assertFalse(eng.calibrator.done, "vắng 8,5 s: hiệu chuẩn lại")

    def test_bat_camera_thi_hieu_chuan_lai(self):
        from browser_engine import BrowserEngine
        eng = BrowserEngine(log=lambda *a: None, clock=lambda: 0.0)
        eng.calibrator.baseline.shoulder_ratio = 0.3
        eng.camera_on()
        self.assertFalse(eng.calibrator.done)



class TestThoiGianDuyTri(unittest.TestCase):
    """Mặc định: sai < 5 s → tiếp tục theo dõi; 5–15 s → "cần chú ý" (không đọc / bíp); > 15 s → cảnh báo.
    Ngồi đúng lại → bộ đếm về 0. Thuật toán tính góc / điểm không đổi."""

    def _tr(self):
        return pm.WarningTracker({}, clock=lambda: 0.0, rng=random.Random(1))

    def _warm(self):
        tr = self._tr()
        self.assertEqual(feed(tr, 95, 0.0, 3.0), [])
        return tr

    def test_ba_giai_doan(self):
        tr = self._warm()
        self.assertEqual(feed(tr, 50, 3.0, 7.9), [])
        self.assertEqual(tr.stage(7.9), "ok")                     # < 5 s: tiếp tục theo dõi
        self.assertGreater(tr.bad_held(7.9), 4.5)
        self.assertEqual(feed(tr, 50, 7.9, 17.9), [])            # 5–15 s: không đọc, không bíp
        self.assertEqual(tr.stage(10.0), "attention")
        self.assertEqual(tr.stage(17.8), "attention")
        evs = feed(tr, 50, 17.9, 18.5)
        self.assertEqual([e["kind"] for e in evs], ["warning"])   # > 15 s: cảnh báo một lần
        self.assertEqual(tr.stage(18.4), "alert")

    def test_ngoi_dung_lai_thi_reset_bo_dem(self):
        tr = self._warm()
        feed(tr, 50, 3.0, 12.0)                                   # 9 s sai → đang "cần chú ý"
        self.assertEqual(tr.stage(11.9), "attention")
        feed(tr, 95, 12.0, 13.5)                                  # ngồi đúng lại
        self.assertEqual(tr.bad_held(13.4), 0.0)
        self.assertEqual(tr.stage(13.4), "ok")
        self.assertEqual(feed(tr, 50, 13.5, 28.0), [], "đếm lại từ 0: 14,5 s sai vẫn chưa cảnh báo")
        self.assertEqual([e["kind"] for e in feed(tr, 50, 28.0, 29.0)], ["warning"])

    def test_sai_chap_chon_duoi_15s_khong_bao_gio_canh_bao(self):
        tr = self._warm()
        evs = []
        t = 3.0
        for _ in range(6):                                        # 10 s sai, 2 s đúng, lặp lại
            evs += feed(tr, 50, t, t + 10.0)
            evs += feed(tr, 95, t + 10.0, t + 12.0)
            t += 12.0
        self.assertEqual(evs, [])

    def test_snapshot_co_khoa_moi(self):
        clock = {"t": 0.0}
        tr = pm.WarningTracker({}, clock=lambda: clock["t"], rng=random.Random(1))
        feed(tr, 95, 0.0, 3.0)
        feed(tr, 50, 3.0, 10.0)
        clock["t"] = 9.9
        snap = tr.snapshot()
        self.assertEqual(snap["posture_stage"], "attention")
        self.assertGreater(snap["bad_hold_sec"], 6.0)
        for key in ("alert_text", "alert_code", "warning_active"):     # khoá cũ giữ nguyên
            self.assertIn(key, snap)

    def test_fsm_mac_dinh_15s(self):
        from camera_fsm import DEFAULTS
        from browser_engine import DEFAULT_SETTINGS
        self.assertEqual(DEFAULTS["required_duration"], 15.0)
        self.assertEqual(DEFAULT_SETTINGS["required_duration"], 15.0)


if __name__ == "__main__":
    unittest.main()
