"""
Kiểm thử thuật toán tư thế bằng keypoint TỔNG HỢP.
Không cần webcam, không cần exp.pt, không cần ultralytics.

Chạy:  python -m unittest discover -s tests -v
"""

import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import posture_algorithms as pa  # noqa: E402
import posture_messages as pm  # noqa: E402

W, H = 640, 480


def good_person() -> np.ndarray:
    """Người ngồi chuẩn, nhìn thẳng camera, khung 640×480, vai rộng 160px."""
    kp = np.zeros((17, 3))
    pts = {
        pa.NOSE: (320, 240),
        pa.L_EYE: (335, 222), pa.R_EYE: (305, 222),
        pa.L_EAR: (350, 233), pa.R_EAR: (290, 233),     # tai cao hơn vai 67px ≈ 0,42 × 160
        pa.L_SH: (400, 300), pa.R_SH: (240, 300),
        pa.L_EL: (430, 390), pa.R_EL: (210, 390),
        pa.L_WR: (370, 430), pa.R_WR: (270, 430),       # khuỷu ≈ 105°
        pa.L_HIP: (380, 470), pa.R_HIP: (260, 470),
    }
    for i, (x, y) in pts.items():
        kp[i] = (x, y, 0.9)
    return kp


def rotate(kp, deg, center, idx=None):
    """Xoay (một phần) keypoint quanh `center`. deg > 0 = phần trên dồn sang trái người dùng."""
    out = kp.copy()
    t = math.radians(deg)
    rot = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])
    idx = range(len(kp)) if idx is None else idx
    c = np.asarray(center, dtype=float)
    for i in idx:
        out[i, :2] = c + rot @ (kp[i, :2] - c)
    return out


def scale(kp, s, center=(W / 2, H / 2)):
    out = kp.copy()
    c = np.asarray(center, dtype=float)
    out[:, :2] = c + (kp[:, :2] - c) * s
    return out


HEAD = [pa.NOSE, pa.L_EYE, pa.R_EYE, pa.L_EAR, pa.R_EAR]
UPPER = HEAD + [pa.L_SH, pa.R_SH, pa.L_EL, pa.R_EL, pa.L_WR, pa.R_WR]


def analyze(kp, **kw):
    return pa.analyze_keypoints(kp, W, H, **kw)


class TestCoBan(unittest.TestCase):
    def test_ngoi_chuan(self):
        r = analyze(good_person())
        self.assertTrue(r.person_detected)
        self.assertEqual(r.alerts, [])
        self.assertGreaterEqual(r.score, 95)
        self.assertAlmostEqual(r.metrics["head_rise_ratio"], 0.42, delta=0.02)

    def test_khong_co_nguoi(self):
        r = pa.analyze_keypoints(None, W, H)
        self.assertFalse(r.person_detected)
        self.assertEqual(r.alerts, [])
        r2 = analyze(np.zeros((17, 3)))
        self.assertFalse(r2.person_detected)

    def test_khong_thay_vai(self):
        kp = good_person()
        kp[pa.L_SH, 2] = 0.1
        r = analyze(kp)
        self.assertTrue(r.person_detected)
        self.assertEqual(r.alerts, [])
        self.assertEqual(r.score, 100)


class TestLoiTuThe(unittest.TestCase):
    def test_gu_lung(self):
        kp = good_person()
        for i in HEAD:
            kp[i, 1] += 32            # đầu tụt xuống: còn ~0,22 bề rộng vai
        r = analyze(kp)
        self.assertIn("HUNCHED_BACK", r.alerts)
        self.assertNotIn("LYING_ON_DESK", r.alerts)
        self.assertLess(r.score, 70)

    def test_guc_ban(self):
        kp = good_person()
        for i in HEAD:
            kp[i, 1] += 72            # tai ngang/thấp hơn vai
        r = analyze(kp)
        self.assertIn("LYING_ON_DESK", r.alerts)
        self.assertNotIn("HUNCHED_BACK", r.alerts, "gục bàn đã bao gồm gù, không trừ trùng")
        self.assertLessEqual(r.score, 55)

    def test_nghieng_dau_trai_phai_dung_dau(self):
        center = (320, 230)
        r_left = analyze(rotate(good_person(), 20, center, HEAD))
        self.assertIn("HEAD_TILT", r_left.alerts)
        self.assertGreater(r_left.metrics["head_tilt_signed_deg"], 15)
        r_right = analyze(rotate(good_person(), -20, center, HEAD))
        self.assertIn("HEAD_TILT", r_right.alerts)
        self.assertLess(r_right.metrics["head_tilt_signed_deg"], -15)
        self.assertIn("trái", " ".join(r_left.reasons))
        self.assertIn("phải", " ".join(r_right.reasons))

    def test_lech_vai(self):
        kp = good_person()
        t = math.radians(15)
        kp[pa.L_SH, :2] = kp[pa.R_SH, :2] + 160 * np.array([math.cos(t), math.sin(t)])
        r = analyze(kp)
        self.assertIn("SHOULDER_TILT", r.alerts)
        self.assertGreater(r.metrics["shoulder_tilt_signed_deg"], 10, "vai trái thấp → dấu dương")

    def test_nghieng_than_khong_bao_nham_lech_vai(self):
        hip_c = (320, 470)
        r = analyze(rotate(good_person(), 25, hip_c, UPPER))
        self.assertIn("TRUNK_LEAN", r.alerts)
        self.assertNotIn("SHOULDER_TILT", r.alerts)
        self.assertNotIn("HEAD_TILT", r.alerts)
        self.assertNotIn("HIP_TILT", r.alerts)
        self.assertGreater(r.metrics["trunk_lean_signed_deg"], 20)

    def test_lech_hong(self):
        kp = good_person()
        kp[pa.R_HIP, 1] -= 30          # hông phải nhô lên = hông trái thấp hơn (vẫn nằm trong khung)
        r = analyze(kp)
        self.assertIn("HIP_TILT", r.alerts)
        self.assertGreater(r.metrics["hip_tilt_signed_deg"], 0)

    def test_qua_gan_chua_hieu_chuan(self):
        r = analyze(scale(good_person(), 2.3))
        self.assertIn("TOO_CLOSE", r.alerts)

    def test_qua_gan_da_hieu_chuan(self):
        base = pa.Baseline(shoulder_ratio=0.6, head_rise=0.42, camera_roll_deg=0.0)   # vai 288px / 480
        self.assertNotIn("TOO_CLOSE", analyze(scale(good_person(), 1.8 * 1.2), baseline=base).alerts)
        self.assertIn("TOO_CLOSE", analyze(scale(good_person(), 1.8 * 1.45), baseline=base).alerts)

    def test_hieu_chuan_luc_ngoi_xa_khong_bao_qua_gan_suot_phien(self):
        """edge.log 19/12: hiệu chuẩn vai/khung = 0,375 (ngồi xa) → ngồi bình thường 0,6 bị báo "quá gần" mãi."""
        base = pa.Baseline(shoulder_ratio=0.375, head_rise=0.42, camera_roll_deg=0.0)
        self.assertNotIn("TOO_CLOSE", analyze(scale(good_person(), 1.8), baseline=base).alerts)
        self.assertIn("TOO_CLOSE", analyze(scale(good_person(), 2.3), baseline=base).alerts)

    def test_dau_lech_ngang_la_lech_dau_khong_phai_gu(self):
        kp = good_person()
        for i in HEAD:
            kp[i, 0] -= 40            # đầu dồn sang phải người dùng (ảnh không lật: bên trái ảnh)
        r = analyze(kp)
        self.assertNotIn("HUNCHED_BACK", r.alerts)
        self.assertIn("HEAD_TILT", r.alerts)
        msg = pm.build_message(r.metrics, r.alerts, r.score)
        self.assertIn("nghiêng đầu sang phải", msg["text"])
        self.assertNotIn("gù", msg["text"])

    def test_cui_dau_nhe_khong_bi_phong_to_thanh_lech_co(self):
        """Đầu tụt 15% (chưa tới ngưỡng gù 25%) + lệch ngang nhẹ: trước đây góc cổ phình > 25° → báo gù sai."""
        kp = good_person()
        for i in HEAD:
            kp[i, 1] += 10
            kp[i, 0] += 25
        r = analyze(kp)
        self.assertEqual([c for c in r.alerts if c in ("HUNCHED_BACK", "HEAD_TILT")], [])


class TestBatBienKichThuocVaCamera(unittest.TestCase):
    def test_ngoi_xa_khong_doi_ket_qua(self):
        near = analyze(good_person())
        far = analyze(scale(good_person(), 0.5))
        self.assertEqual(far.alerts, [])
        for k in ("head_tilt_deg", "shoulder_tilt_deg", "trunk_lean_deg", "neck_angle_deg"):
            self.assertAlmostEqual(near.metrics[k], far.metrics[k], delta=0.5, msg=k)
        self.assertAlmostEqual(near.metrics["head_rise_ratio"], far.metrics["head_rise_ratio"], delta=0.01)

    def test_gu_lung_khi_ngoi_xa_van_phat_hien(self):
        kp = good_person()
        for i in HEAD:
            kp[i, 1] += 32
        self.assertIn("HUNCHED_BACK", analyze(scale(kp, 0.5)).alerts)

    def test_camera_nghieng_8_do(self):
        """Chưa hiệu chuẩn thì không tách được camera nghiêng với người nghiêng (ngưỡng thân 10°);
        camera nghiêng 8° chưa báo, đầu / vai vẫn đo đúng 0°. Sau hiệu chuẩn: xem test kế tiếp."""
        r = analyze(rotate(good_person(), 8, (W / 2, H / 2)))
        self.assertEqual(r.alerts, [], r.reasons)
        self.assertAlmostEqual(r.metrics["head_tilt_signed_deg"], 0, delta=0.5)
        self.assertAlmostEqual(r.metrics["shoulder_tilt_signed_deg"], 0, delta=0.5)
        self.assertAlmostEqual(r.metrics["trunk_lean_signed_deg"], 8, delta=0.5)

    def test_camera_nghieng_sau_hieu_chuan_ve_0(self):
        rotated = rotate(good_person(), 10, (W / 2, H / 2))
        cal = pa.BaselineCalibrator(duration=3.0)
        t = 100.0
        done = False
        while not done and t < 110:
            done = cal.feed(analyze(rotated, baseline=cal.baseline), t)
            t += 0.1
        self.assertTrue(done)
        self.assertAlmostEqual(cal.baseline.camera_roll_deg, 10, delta=0.5)
        r = analyze(rotated, baseline=cal.baseline)
        self.assertAlmostEqual(r.metrics["trunk_lean_signed_deg"], 0, delta=0.5)
        self.assertAlmostEqual(r.metrics["hip_tilt_signed_deg"], 0, delta=0.5)

    def test_camera_nghieng_van_bat_duoc_nghieng_dau(self):
        kp = rotate(good_person(), 20, (320, 230), HEAD)
        kp = rotate(kp, 10, (W / 2, H / 2))
        r = analyze(kp)
        self.assertIn("HEAD_TILT", r.alerts)
        self.assertAlmostEqual(r.metrics["head_tilt_signed_deg"], 20, delta=1)


class TestKhuyuTay(unittest.TestCase):
    def test_tay_phai_dung_elbow_max_tu_settings(self):
        kp = good_person()
        kp[pa.R_WR, :2] = (190, 470)          # tay phải gần như duỗi thẳng ≈ 175,7°
        r = analyze(kp)
        self.assertIn("ARM_OVEREXTEND", r.alerts)
        self.assertGreater(r.metrics["elbow_angle_r_deg"], 170)
        self.assertNotIn("ARM_OVEREXTEND", analyze(kp, thresholds={"elbow_max": 179}).alerts)

    def test_tay_gap_qua_muc(self):
        kp = good_person()
        kp[pa.L_WR, :2] = (410, 320)          # cổ tay sát vai → góc rất nhỏ
        r = analyze(kp)
        self.assertIn("ARM_OVERBENT", r.alerts)


class TestDiemSo(unittest.TestCase):
    def test_moi_loi_chi_tru_mot_lan(self):
        kp = good_person()
        for i in HEAD:
            kp[i, 1] += 32
        r = analyze(kp)
        self.assertEqual(r.score, pa.compute_score(r.severities))
        self.assertEqual(len(r.alerts), len(set(r.alerts)))

    def test_cong_thuc(self):
        self.assertEqual(pa.compute_score({}), 100)
        self.assertEqual(pa.compute_score({"HUNCHED_BACK": 0.0}), 70)    # 100 − 50×0,6
        self.assertEqual(pa.compute_score({"HUNCHED_BACK": 0.5}), 50)    # trừ đủ trọng số
        self.assertEqual(pa.compute_score({"HUNCHED_BACK": 9.0}), 50)    # chặn trên
        self.assertEqual(pa.compute_score({k: 5.0 for k in pa.SCORE_WEIGHTS}), 0)

    def test_hysteresis(self):
        h = pa.PostureHysteresis()
        seq = [95, 84, 81, 79, 82, 84, 85, 86, 82]        # vào xấu < 80, thoát > 85
        out = [h.update(s) for s in seq]
        self.assertEqual(out, [False, False, False, True, True, True, True, False, False])


class TestLamMuot(unittest.TestCase):
    def test_giam_rung_khi_dung_yen(self):
        rng = np.random.default_rng(0)
        sm = pa.KeypointSmoother()
        base = good_person()
        raw_err, out_err = [], []
        for k in range(60):
            noisy = base.copy()
            noisy[:, :2] += rng.normal(0, 3, size=(17, 2))
            out = sm.smooth(noisy, 10 + k / 15, H)
            if k > 10:
                raw_err.append(np.abs(noisy[:13, :2] - base[:13, :2]).mean())
                out_err.append(np.abs(out[:13, :2] - base[:13, :2]).mean())
        self.assertLess(np.mean(out_err), np.mean(raw_err) * 0.6)

    def test_reset_khi_mat_nguoi_qua_1s(self):
        sm = pa.KeypointSmoother(reset_after=1.0)
        a = good_person()
        sm.smooth(a, 0.0, H)
        b = a.copy()
        b[:, 0] += 200
        out = sm.smooth(b, 2.5, H)                 # mất người 2,5s → không kéo "bóng ma"
        np.testing.assert_allclose(out[:, :2], b[:, :2])

    def test_khop_khong_thay_tra_ve_tho(self):
        sm = pa.KeypointSmoother()
        a = good_person()
        sm.smooth(a, 0.0, H)
        b = a.copy()
        b[pa.L_HIP] = (0, 0, 0.1)
        out = sm.smooth(b, 0.05, H)
        np.testing.assert_allclose(out[pa.L_HIP, :2], (0, 0))


class TestChonNguoi(unittest.TestCase):
    def test_chon_nguoi_gan_tam(self):
        centre = good_person()
        side = good_person()
        side[:, 0] += 260
        idx, kp = pa.select_primary_person([side, centre], W, H)
        self.assertEqual(idx, 1)

    def test_bo_qua_nguoi_thieu_than_tren(self):
        partial = good_person()
        partial[:7, 2] = 0.1
        idx, _ = pa.select_primary_person([partial], W, H)
        self.assertIsNone(idx)


class TestLechTuNhienHaiPhiaNhuNhau(unittest.TestCase):
    """Camera điện thoại đặt lệch / dáng quen: lúc ngồi chuẩn đầu đã lệch 7° so với vai. Trước đây
    nghiêng một phía 8° đã báo còn phía kia phải nghiêng 21° → hiệu chuẩn giờ học và trừ độ lệch đó."""

    CENTER = (320, 230)

    def _calibrated(self, natural_deg):
        cal = pa.BaselineCalibrator(duration=3.0)
        neutral = rotate(good_person(), natural_deg, self.CENTER, HEAD)
        t = 0.0
        while not cal.done and t < 10:
            cal.feed(analyze(neutral, baseline=cal.baseline), t)
            t += 0.2
        self.assertTrue(cal.done)
        return cal.baseline

    def test_hoc_do_lech_dau(self):
        b = self._calibrated(7)
        self.assertAlmostEqual(b.head_tilt_deg, 7, delta=0.6)
        r = analyze(rotate(good_person(), 7, self.CENTER, HEAD), baseline=b)
        self.assertAlmostEqual(r.metrics["head_tilt_signed_deg"], 0, delta=0.6)
        self.assertNotIn("HEAD_TILT", r.alerts)

    def test_nghieng_trai_phai_cung_do_nhay(self):
        b = self._calibrated(7)
        for delta in (10, -10):                     # nghiêng 10° mỗi phía so với dáng chuẩn → chưa báo
            r = analyze(rotate(good_person(), 7 + delta, self.CENTER, HEAD), baseline=b)
            self.assertNotIn("HEAD_TILT", r.alerts, f"nghiêng {delta}°")
        for delta, side in ((18, "trái"), (-18, "phải")):   # 18° mỗi phía → cả hai đều báo, đúng hướng
            r = analyze(rotate(good_person(), 7 + delta, self.CENTER, HEAD), baseline=b)
            self.assertIn("HEAD_TILT", r.alerts, f"nghiêng {delta}°")
            self.assertIn(side, " ".join(r.reasons))
            self.assertAlmostEqual(abs(r.metrics["head_tilt_signed_deg"]), 18, delta=1)

    def test_do_lech_bi_chan_tran(self):
        """Lỡ hiệu chuẩn khi đang nghiêng 12° → chỉ trừ tối đa 8°, phía kia vẫn báo được."""
        b = self._calibrated(12)
        self.assertAlmostEqual(b.head_tilt_deg, pa.MAX_HEAD_OFFSET_DEG, delta=0.01)
        r = analyze(rotate(good_person(), 12 + 20, self.CENTER, HEAD), baseline=b)
        self.assertIn("HEAD_TILT", r.alerts)

    def test_chua_hieu_chuan_van_do_duoc(self):
        r = analyze(rotate(good_person(), 20, self.CENTER, HEAD))
        self.assertGreater(r.metrics["head_tilt_signed_deg"], 15)

    def test_chua_hieu_chuan_giu_nguyen_nhu_cu(self):
        r = analyze(rotate(good_person(), 20, self.CENTER, HEAD))
        self.assertGreater(r.metrics["head_tilt_signed_deg"], 15)
        self.assertEqual(pa.Baseline().head_tilt_deg, 0.0)


def no_hips(kp, conf=0.0):
    """Camera điện thoại đặt trên bàn: không thấy hông (hoặc MediaPipe đoán hông với độ tin cậy thấp)."""
    out = kp.copy()
    out[[pa.L_HIP, pa.R_HIP], 2] = conf
    return out


class TestNghiengNguoiKhongThayHong(unittest.TestCase):
    """Lỗi thật trên điện thoại: hông ngoài khung nhưng được đoán mò → nghiêng phải báo, nghiêng trái không.
    Giờ không có hông chắc chắn thì đo bằng độ xoay đường vai so với lúc hiệu chuẩn → hai phía y hệt nhau,
    và ngồi dịch ngang (không nghiêng) không bị tính là nghiêng."""

    PIVOT = (320, 560)                    # hông thật nằm dưới mép khung

    def _calibrated(self, hip_conf=0.0):
        cal = pa.BaselineCalibrator(duration=3.0)
        t = 0.0
        while not cal.done and t < 10:
            cal.feed(analyze(no_hips(good_person(), hip_conf), baseline=cal.baseline), t)
            t += 0.2
        self.assertTrue(cal.done)
        return cal.baseline

    def _lean(self, deg, base, hip_conf=0.0):
        kp = rotate(good_person(), deg, self.PIVOT, UPPER)
        return analyze(no_hips(kp, hip_conf), baseline=base)

    def test_nghieng_trai_phai_doi_xung(self):
        base = self._calibrated()
        left, right = self._lean(12, base), self._lean(-12, base)
        self.assertIn("TRUNK_LEAN", left.alerts)
        self.assertIn("TRUNK_LEAN", right.alerts)
        self.assertIn("trái", " ".join(left.reasons))
        self.assertIn("phải", " ".join(right.reasons))
        self.assertAlmostEqual(left.metrics["trunk_lean_signed_deg"], -right.metrics["trunk_lean_signed_deg"], delta=0.5)
        self.assertLess(left.score, 80)
        self.assertLess(right.score, 80)

    def test_nghieng_rat_nhe_khong_bao(self):
        base = self._calibrated()
        for d in (4, -4):
            self.assertNotIn("TRUNK_LEAN", self._lean(d, base).alerts, f"{d}°")

    def test_hong_doan_mo_bi_bo_qua(self):
        """Hông đoán mò (độ tin cậy 0,45) kéo lệch trục thân một phía → phải bị bỏ qua."""
        base = self._calibrated(hip_conf=0.45)
        kp = rotate(good_person(), 12, self.PIVOT, UPPER)
        kp = no_hips(kp, 0.45)
        kp[[pa.L_HIP, pa.R_HIP], 0] += 60          # hông đoán lệch hẳn sang một bên
        r = analyze(kp, baseline=base)
        self.assertIn("TRUNK_LEAN", r.alerts)
        self.assertIn("trái", " ".join(r.reasons))

    def test_dich_ca_nguoi_khong_nghieng_chi_bao_nhe(self):
        """Ngồi lệch chỗ (dịch ngang, không nghiêng) → chỉ nửa phần dịch tính vào nghiêng thân."""
        base = self._calibrated()
        kp = good_person()
        kp[:, 0] += 25
        r = analyze(no_hips(kp), baseline=base)
        self.assertLess(abs(r.metrics["trunk_lean_signed_deg"]), 6)

    def test_ngoi_thang_lech_cho_khong_bao_loi(self):
        """edge.log 20/12: ngồi thẳng nhưng dịch ghế ~0,9 bề rộng vai → bị báo nghiêng phải + vai trái thấp +
        đầu lệch trái. Dịch ngang hai phía đều không được sinh lỗi nào."""
        base = self._calibrated()
        for dx in (-144, 144):
            kp = good_person()
            kp[:, 0] += dx
            r = analyze(no_hips(kp), baseline=base)
            self.assertEqual(r.alerts, [], f"dx={dx}: {r.reasons}")
            self.assertEqual(r.score, 100)


if __name__ == "__main__":
    unittest.main()
