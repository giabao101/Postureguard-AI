"""Kiểm thử state machine camera (không cần camera thật)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from camera_fsm import CameraFSM, State  # noqa: E402


def kinds(actions):
    return [a.kind for a in actions]


def run_frames(fsm, t0, seconds, is_bad, person=True, fps=10):
    acts = []
    t = t0
    for _ in range(int(seconds * fps)):
        acts += fsm.on_frame(is_bad, person, ["HUNCHED_BACK"], "gù lưng", now=t)
        t += 1 / fps
    return acts, t


class TestLuongTuDong(unittest.TestCase):
    def setUp(self):
        self.fsm = CameraFSM(settings={"required_duration": 5, "cooldown_sec": 10,
                                       "good_posture_duration": 3}, log=lambda *_: None)

    def test_cam_bien_sai_3s_moi_bat_cam(self):
        self.assertEqual(self.fsm.on_sensor(30, now=0), [])
        self.assertEqual(self.fsm.on_sensor(30, now=2.9), [])
        self.assertEqual(kinds(self.fsm.on_sensor(30, now=3.0)), ["camera_on"])
        self.assertEqual(self.fsm.state, State.ARDUINO_TRIGGER)

    def test_cam_bien_tot_lai_thi_reset(self):
        self.fsm.on_sensor(30, now=0)
        self.fsm.on_sensor(90, now=2)
        self.assertEqual(self.fsm.on_sensor(30, now=4), [])

    def test_bao_dong_gia_tu_tat_cam(self):
        self.fsm.on_sensor(30, now=0)
        self.fsm.on_sensor(30, now=3)
        acts, _ = run_frames(self.fsm, 3.1, 3.5, is_bad=False)
        self.assertEqual(kinds(acts), ["camera_off"])
        self.assertEqual(self.fsm.state, State.IDLE)

    def test_luong_day_du(self):
        self.fsm.on_sensor(30, now=0)
        self.fsm.on_sensor(30, now=3)
        acts, t = run_frames(self.fsm, 3.1, 6, is_bad=True)
        self.assertEqual(kinds(acts), ["alert"])
        self.assertEqual(self.fsm.state, State.COOLDOWN)
        acts, t = run_frames(self.fsm, t, 20, is_bad=True)
        self.assertEqual(acts, [], "mỗi đợt sai chỉ nhắc một lần")
        acts, t = run_frames(self.fsm, t, 1, is_bad=False)
        self.assertEqual(self.fsm.state, State.GOOD_CONFIRM)
        acts, t = run_frames(self.fsm, t, 3, is_bad=False)
        self.assertEqual(kinds(acts), ["camera_off"])
        self.assertEqual(self.fsm.state, State.IDLE)
        steps = [h[2] for h in self.fsm.history]
        self.assertEqual(steps, ["ARDUINO_TRIGGER", "AI_CONFIRM", "ALERT", "COOLDOWN", "GOOD_CONFIRM", "IDLE"])

    def test_sai_lai_trong_luc_xac_nhan_tot(self):
        self.fsm.on_sensor(30, now=0)
        self.fsm.on_sensor(30, now=3)
        _, t = run_frames(self.fsm, 3.1, 6, is_bad=True)
        _, t = run_frames(self.fsm, t, 1, is_bad=False)
        _, t = run_frames(self.fsm, t, 0.5, is_bad=True)
        self.assertEqual(self.fsm.state, State.AI_CONFIRM)

    def test_cooldown_giua_hai_dot(self):
        self.fsm.on_sensor(30, now=0)
        self.fsm.on_sensor(30, now=3)
        acts1, t = run_frames(self.fsm, 3.1, 5.5, is_bad=True)          # nhắc lần 1 ≈ t=8,1
        _, t = run_frames(self.fsm, t, 1, is_bad=False)                 # GOOD_CONFIRM
        _, t = run_frames(self.fsm, t, 0.2, is_bad=True)                # AI_CONFIRM lại
        acts2, t = run_frames(self.fsm, t, 5.2, is_bad=True)            # đủ 5s nhưng chưa hết cooldown
        self.assertEqual(kinds(acts1), ["alert"])
        self.assertEqual(acts2, [])
        acts3, t = run_frames(self.fsm, t, 4, is_bad=True)              # hết cooldown ≈ t=18,1
        self.assertEqual(kinds(acts3), ["alert"])

    def test_mo_cam_loi_cho_thu_lai(self):
        self.fsm.on_sensor(30, now=0)
        self.fsm.on_sensor(30, now=3)
        self.assertEqual(kinds(self.fsm.on_camera_failed(now=3.5)), ["camera_off"])
        self.assertEqual(self.fsm.on_sensor(30, now=7), [])             # còn trong 10s chờ
        self.assertEqual(kinds(self.fsm.on_sensor(30, now=14)), ["camera_on"])


class TestThuCongVaHenGio(unittest.TestCase):
    def setUp(self):
        self.fsm = CameraFSM(settings={"required_duration": 5, "cooldown_sec": 10,
                                       "good_posture_duration": 3}, log=lambda *_: None)

    def test_bat_tay_khong_tu_tat(self):
        self.assertEqual(kinds(self.fsm.camera_on_request(now=0)), ["camera_on"])
        self.assertTrue(self.fsm.manual)
        acts, _ = run_frames(self.fsm, 0.1, 10, is_bad=False)
        self.assertEqual(acts, [])
        self.assertTrue(self.fsm.camera_active)
        self.assertEqual(kinds(self.fsm.camera_off_request(now=20)), ["camera_off"])

    def test_thu_cong_bo_qua_cam_bien(self):
        self.fsm.set_manual(True, now=0)
        self.fsm.on_sensor(10, now=0)
        self.assertEqual(self.fsm.on_sensor(10, now=10), [])

    def test_het_gio_con_nguoi(self):
        self.assertEqual(kinds(self.fsm.on_timer_expired(now=0)), ["camera_on"])
        acts, _ = run_frames(self.fsm, 0.1, 3.5, is_bad=False, person=True)
        self.assertIn("timer_alert", kinds(acts))
        self.assertTrue(self.fsm.camera_active)

    def test_het_gio_khong_con_nguoi(self):
        self.fsm.on_timer_expired(now=0)
        acts, _ = run_frames(self.fsm, 0.1, 3.5, is_bad=False, person=False)
        self.assertEqual(kinds(acts), ["camera_off"])


if __name__ == "__main__":
    unittest.main()
