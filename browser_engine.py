"""
browser_engine.py — Xử lý tư thế cho chế độ "camera của trình duyệt" (chạy trên Render)
═══════════════════════════════════════════════════════════════════════════
Trình duyệt chạy MediaPipe Pose, đổi 33 điểm BlazePose → 17 điểm COCO và gửi lên ~5 lần/giây.
Module này chấm điểm bằng ĐÚNG thuật toán của PC Mini (posture_algorithms: làm mượt One-Euro,
hiệu chuẩn 3 giây, hysteresis 55/70) và điều khiển camera/cảnh báo bằng CameraFSM.

Chỉ dùng numpy — không cần cv2/torch → chạy được trên Render gói Free.
"""

from __future__ import annotations

import math
import threading
import time

import numpy as np

import posture_algorithms as pa
from camera_fsm import CameraFSM
from posture_messages import WARNING_DEFAULTS

DEFAULT_SETTINGS = {
    "required_duration": 5.0, "cooldown_sec": 10.0, "good_posture_duration": 3.0,
    "head_tilt": 14.0, "hunch_angle": 25.0, "slouch_drop": 0.25, "shoulder_tilt": 12.0,
    "trunk_lean": 18.0, "hip_tilt": 10.0, "elbow_max": 145.0, "elbow_min": 60.0,
    "too_close_ratio": 0.70, "too_close_factor": 1.30, "timer_duration": 45,
    **WARNING_DEFAULTS,
}
# Action được tính là MỘT lần nhắc (đếm, bíp, đọc); alert quiet = đợt đã được "warning" nhắc rồi
ALERT_KINDS = ("alert", "timer_alert", "warning")


def is_alert(a) -> bool:
    return a.kind in ALERT_KINDS and not getattr(a, "quiet", False)
ACTIVE_WINDOW = 10.0          # có pose trong 10 giây gần nhất → coi trình duyệt đang giữ camera
RECALIBRATE_ABSENT_SEC = 8.0  # vắng người lâu hơn → quên tư thế chuẩn cũ, ngồi lại thì hiệu chuẩn lại
_METRIC_KEYS = ["head_tilt_deg", "neck_angle_deg", "shoulder_tilt_deg", "trunk_lean_deg", "hip_tilt_deg",
                "elbow_angle_l_deg", "elbow_angle_r_deg", "posture_score", "head_tilt_signed_deg",
                "shoulder_tilt_signed_deg", "trunk_lean_signed_deg", "hip_tilt_signed_deg", "head_rise_ratio"]


def validate_keypoints(raw, w, h):
    """
    Kiểm tra dữ liệu từ trình duyệt. Trả về (mảng 17×3 hoặc None nếu không có người, w, h).
    Ném ValueError nếu sai định dạng.
    """
    w, h = float(w), float(h)
    if not (32 <= w <= 4096 and 32 <= h <= 4096):
        raise ValueError("Kích thước khung hình không hợp lệ")
    if raw is None or raw == []:
        return None, w, h
    arr = np.asarray(raw, dtype=float)
    if arr.shape != (17, 3) or not np.all(np.isfinite(arr)):
        raise ValueError("Cần đúng 17 điểm [x, y, độ_tin_cậy]")
    arr[:, 0] = np.clip(arr[:, 0], -w, 2 * w)
    arr[:, 1] = np.clip(arr[:, 1], -h, 2 * h)
    arr[:, 2] = np.clip(arr[:, 2], 0.0, 1.0)
    return arr, w, h


class BrowserEngine:
    def __init__(self, settings: dict | None = None, clock=time.time, log=print):
        self.settings = dict(DEFAULT_SETTINGS)
        if settings:
            self.settings.update(settings)
        self._clock = clock
        self.fsm = CameraFSM(settings=self.settings, log=log, clock=clock)
        self.smoother = pa.KeypointSmoother(reset_after=1.0)
        self.calibrator = pa.BaselineCalibrator(duration=3.0)
        self.hysteresis = pa.PostureHysteresis()
        self.lock = threading.Lock()
        self.last_pose = 0.0
        self.bad_since = None
        self.last_kp = None
        self._absent_since = None
        self.stats = {
            "total_frames": 0, "total_bad_postures": 0, "total_alerts": 0,
            "last_status": "WAITING", "last_reason": "Chưa bật camera",
            "bad_duration_sec": 0.0, "last_metrics": {k: 0.0 for k in _METRIC_KEYS},
        }
        self.stats["last_metrics"]["posture_score"] = 100

    # ── cấu hình ──────────────────────────────────────────────────────────────
    def update_settings(self, data: dict):
        with self.lock:
            for k, v in data.items():
                if k in self.settings:
                    try:
                        self.settings[k] = float(v)
                    except (TypeError, ValueError):
                        pass

    def _warn_below(self) -> float:
        try:
            return float(self.settings.get("alert_score_threshold", pa.ENTER_BAD_SCORE))
        except (TypeError, ValueError):
            return float(pa.ENTER_BAD_SCORE)

    def recalibrate(self):
        with self.lock:
            self.calibrator.reset()
            self.hysteresis.reset()

    # ── xử lý một khung ───────────────────────────────────────────────────────
    def process_pose(self, kp, w: float, h: float, now: float | None = None):
        """kp: mảng 17×3 (pixel) hoặc None. Trả về (kết_quả cho trình duyệt, actions của FSM)."""
        now = self._clock() if now is None else now
        with self.lock:
            self.last_pose = now
            if kp is None:
                self.hysteresis.reset()
                res = pa.analyze_keypoints(None, w, h, self.settings)
                is_bad = False
                # Vắng lâu → lần ngồi xuống sau có thể đổi máy/đổi chỗ đặt camera: hiệu chuẩn lại
                self._absent_since = self._absent_since or now
                if now - self._absent_since >= RECALIBRATE_ABSENT_SEC:
                    self.calibrator.reset()
            else:
                self._absent_since = None
                smooth = self.smoother.smooth(kp, now, h)
                res = pa.analyze_keypoints(smooth, w, h, self.settings, self.calibrator.baseline)
                self.calibrator.feed(res, now)
                # Ngưỡng "sai" theo đúng ngưỡng cảnh báo trong Cài đặt (mặc định 80), thoát khi > +5
                warn = self._warn_below()
                self.hysteresis.enter_bad, self.hysteresis.exit_bad = warn, warn + 5
                is_bad = self.hysteresis.update(res.score)
                self.last_kp = smooth
            person = res.person_detected
            self.bad_since = (self.bad_since or now) if is_bad else None
            st = self.stats
            st["total_frames"] += 1
            st["total_bad_postures"] += int(is_bad)
            st["last_status"] = "BAD_POSTURE" if is_bad else ("GOOD_POSTURE" if person else "NO_PERSON")
            st["last_reason"] = res.summary
            st["bad_duration_sec"] = round(now - self.bad_since, 1) if self.bad_since else 0.0
            m = res.metrics
            st["last_metrics"] = {k: (int(m.get(k, 100)) if k == "posture_score"
                                      else round(float(m.get(k, 0.0)), 3 if k == "head_rise_ratio" else 1))
                                  for k in _METRIC_KEYS}
            alerts, reason = list(res.alerts), res.summary
        actions = self.fsm.on_frame(is_bad, person, alerts, reason, now=now, score=res.score, metrics=res.metrics)
        with self.lock:
            for a in actions:
                if is_alert(a):
                    self.stats["total_alerts"] += 1
        return {
            "score": res.score, "is_bad": is_bad, "person": person, "alerts": alerts,
            "reason": reason, "calibrated": self.calibrator.done, "warn_below": self._warn_below(),
            "calibration_progress": round(self.calibrator.progress(now), 2),
            "camera_active": self.fsm.camera_active,
            "keypoints": None if self.last_kp is None or not person else
            [[round(float(x), 1), round(float(y), 1), round(float(c), 2)] for x, y, c in self.last_kp],
        }, actions

    # ── sự kiện khác (đếm cảnh báo hộ FSM) ────────────────────────────────────
    def _count(self, actions):
        with self.lock:
            for a in actions:
                if is_alert(a):
                    self.stats["total_alerts"] += 1
        return actions

    def on_sensor(self, score: float, now=None):
        return self._count(self.fsm.on_sensor(score, now=now))

    def on_timer_expired(self, now=None):
        return self._count(self.fsm.on_timer_expired(now=now))

    def camera_on(self):
        self.recalibrate()            # bật lại camera (có thể là máy khác / góc khác) → học lại tư thế chuẩn
        return self.fsm.camera_on_request()

    def camera_off(self):
        return self.fsm.camera_off_request()

    def set_manual(self, on: bool):
        return self.fsm.set_manual(on)

    # ── trạng thái ────────────────────────────────────────────────────────────
    def active(self, now=None) -> bool:
        now = self._clock() if now is None else now
        return self.fsm.camera_active or (now - self.last_pose) < ACTIVE_WINDOW

    def snapshot(self) -> dict:
        fs = self.fsm.snapshot()
        with self.lock:
            s = dict(self.stats)
            s["last_metrics"] = dict(self.stats["last_metrics"])
            if not fs["camera_active"]:
                s["last_status"] = "WAITING"
                s["bad_duration_sec"] = 0.0
            b = self.calibrator.baseline
            s.update(
                camera_active=fs["camera_active"], manual_mode=fs["manual"], camera_state=fs,
                settings=dict(self.settings),
                calibration={"calibrated": b.calibrated,
                             "progress": round(self.calibrator.progress(self._clock()), 2)},
                cooldown_remaining=round(max(0.0, self.settings["cooldown_sec"]
                                             - (self._clock() - self.fsm.last_alert_time)), 0)
                if math.isfinite(self.fsm.last_alert_time) else 0.0,
            )
        s.update(self.fsm.warnings.snapshot())         # khoá mới: alert_text, alert_code, warning_active
        return s
