"""
pose_detector.py — Lớp vỏ YOLO cho thuật toán tư thế
═══════════════════════════════════════════════════════════════════════════
Luồng xử lý một khung hình:
  YOLO pose (khung thu nhỏ 416px) → TẤT CẢ người trong khung → chọn người gần tâm nhất
  → làm mượt One-Euro → posture_algorithms.analyze_keypoints → hiệu chuẩn 3s đầu
  → hysteresis (xấu khi < 80, tốt lại khi > 85) → vẽ skeleton + HUD.

Toàn bộ logic chấm điểm nằm ở posture_algorithms.py (thuần numpy, có test offline).
File này chỉ lo phần YOLO + vẽ, nên mới cần ultralytics/cv2.
"""

import os
import time

import cv2
import numpy as np

from config import Config
import posture_algorithms as pa

# Model phân lớp riêng (exp.pt) có thể trả về nhãn tư thế xấu → map sang mã lỗi
_CLASS_ALERTS = (
    (("hunched", "cong", "cui"), "HUNCHED_BACK", "Model nhận diện: cong lưng"),
    (("lying", "nam", "guc"), "LYING_ON_DESK", "Model nhận diện: nằm gục bàn"),
)

_BONES = [
    (3, 4, (236, 72, 153)),     # tai–tai
    (5, 6, (0, 245, 160)),      # vai–vai
    (3, 5, (0, 220, 255)),      # tai trái–vai trái
    (4, 6, (0, 220, 255)),      # tai phải–vai phải
    (5, 7, (99, 179, 237)),     # vai–khuỷu trái
    (7, 9, (99, 179, 237)),     # khuỷu–cổ tay trái
    (6, 8, (247, 184, 80)),     # vai–khuỷu phải
    (8, 10, (247, 184, 80)),    # khuỷu–cổ tay phải
    (5, 11, (167, 139, 250)),   # vai–hông trái
    (6, 12, (167, 139, 250)),   # vai–hông phải
    (11, 12, (52, 211, 153)),   # hông–hông
]
_KEY_DOTS = [0, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]


class PostureDetector:
    def __init__(self, model_path: str = Config.MODEL_PATH):
        from ultralytics import YOLO  # import muộn: module khác import file này không bị kéo torch

        target = model_path
        if not os.path.exists(target):
            print(f"[WARN] Không thấy model '{target}', dùng model dự phòng '{Config.FALLBACK_MODEL_PATH}'")
            target = Config.FALLBACK_MODEL_PATH
        print(f"[INFO] Đang nạp model YOLO '{target}'...")
        self.model = YOLO(target)
        self.class_names = getattr(self.model, "names", {}) or {}
        self._thr = dict(pa.DEFAULT_THRESHOLDS)
        self._thr.update({
            "head_tilt": float(Config.HEAD_TILT_THRESHOLD_DEG),
            "hunch_angle": float(Config.HUNCHOVER_ANGLE_THRESHOLD_DEG),
            "too_close_ratio": float(Config.TOO_CLOSE_SHOULDER_RATIO),
        })
        self.smoother = pa.KeypointSmoother(reset_after=1.0)
        self.calibrator = pa.BaselineCalibrator(duration=3.0)
        self.hysteresis = pa.PostureHysteresis()
        self._last_person_time = 0.0

    # ── cấu hình runtime ──────────────────────────────────────────────────────
    def update_thresholds(self, settings: dict):
        for k in self._thr:
            if k in settings and settings[k] is not None:
                self._thr[k] = float(settings[k])

    def recalibrate(self):
        """Xoá baseline, hiệu chuẩn lại trong 3 giây ngồi đúng tiếp theo."""
        self.calibrator.reset()
        self.hysteresis.reset()

    def calibration_status(self) -> dict:
        b = self.calibrator.baseline
        return {
            "calibrated": b.calibrated,
            "progress": round(self.calibrator.progress(time.time()), 2),
            "shoulder_ratio": b.shoulder_ratio,
            "head_rise": b.head_rise,
            "camera_roll_deg": round(b.camera_roll_deg, 1),
        }

    # ── phân tích chính ───────────────────────────────────────────────────────
    def analyze_image(self, image_np: np.ndarray, custom_cfg: dict = None):
        """
        Trả về (has_bad, alerts, reason, annotated, metrics) — giữ nguyên chữ ký cũ.
        has_bad đã qua hysteresis; metrics có thêm person_detected, is_bad, calibrated.
        """
        now = time.time()
        thr = dict(self._thr)
        if custom_cfg:
            for k in thr:
                if k in custom_cfg and custom_cfg[k] is not None:
                    thr[k] = float(custom_cfg[k])

        annotated = image_np.copy()
        h, w = annotated.shape[:2]
        scale_w = 416
        scale_h = max(1, int(416 * h / w))
        small = cv2.resize(image_np, (scale_w, scale_h), interpolation=cv2.INTER_AREA)
        sx, sy = w / scale_w, h / scale_h

        results = self.model(small, conf=Config.CONFIDENCE_THRESHOLD, verbose=False)

        people = []
        extra = {}
        for result in results or []:
            boxes = getattr(result, "boxes", None)
            if boxes is not None:
                for box in boxes:
                    conf = float(box.conf[0].cpu().numpy())
                    name = str(self.class_names.get(int(box.cls[0].cpu().numpy()), "")).lower()
                    if conf < Config.CONFIDENCE_THRESHOLD:
                        continue
                    for keys, code, why in _CLASS_ALERTS:
                        if any(k in name for k in keys):
                            extra[code] = f"{why} ({int(conf * 100)}%)"
            kps = getattr(result, "keypoints", None)
            if kps is not None and len(kps):
                for person in kps.data.cpu().numpy():
                    if len(person) >= 13:
                        p = person.astype(float).copy()
                        p[:, 0] *= sx
                        p[:, 1] *= sy
                        people.append(p)

        _, kp = pa.select_primary_person(people, w, h)
        if kp is None:
            if now - self._last_person_time > 1.0:
                self.smoother.reset()
            self.hysteresis.reset()
            res = pa.analyze_keypoints(None, w, h, thr)
            if extra:
                # Có box tư thế xấu từ model nhưng không có keypoint → vẫn tính là có người
                res = pa.analyze_keypoints(np.zeros((17, 3)), w, h, thr, extra_alerts=extra)
            self._draw_no_person(annotated, w)
            m = res.metrics
            m["person_detected"] = res.person_detected
            m["is_bad"] = False
            return False, res.alerts, res.summary, annotated, m

        self._last_person_time = now
        kp = self.smoother.smooth(kp, now, h)
        res = pa.analyze_keypoints(kp, w, h, thr, self.calibrator.baseline, extra)
        if self.calibrator.feed(res, now):
            b = self.calibrator.baseline
            print(f"[Pose] ✅ Đã hiệu chuẩn: vai/khung={b.shoulder_ratio:.3f}, "
                  f"đầu/vai={b.head_rise:.3f}, camera nghiêng={b.camera_roll_deg:.1f}°")
        is_bad = self.hysteresis.update(res.score)
        m = res.metrics
        m["is_bad"] = is_bad
        self._draw_skeleton(annotated, kp)
        self._draw_hud(annotated, w, is_bad, m, res.summary)
        return is_bad, res.alerts, res.summary, annotated, m

    # ── vẽ ────────────────────────────────────────────────────────────────────
    @staticmethod
    def _draw_skeleton(img, kp):
        vis = kp[:, 2] > pa.VIS
        for i, j, color in _BONES:
            if vis[i] and vis[j]:
                cv2.line(img, (int(kp[i][0]), int(kp[i][1])), (int(kp[j][0]), int(kp[j][1])),
                         color, 3, cv2.LINE_AA)
        for i in _KEY_DOTS:
            if vis[i]:
                c = (int(kp[i][0]), int(kp[i][1]))
                cv2.circle(img, c, 7, (255, 255, 255), -1, cv2.LINE_AA)
                cv2.circle(img, c, 4, (34, 197, 94), -1, cv2.LINE_AA)

    @staticmethod
    def _draw_no_person(img, w):
        cv2.rectangle(img, (20, 20), (w - 20, 72), (24, 24, 37), -1)
        cv2.rectangle(img, (20, 20), (w - 20, 72), (0, 245, 160), 2)
        cv2.putText(img, "CHUA PHAT HIEN NGUOI", (40, 54),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.75, (200, 200, 200), 2, cv2.LINE_AA)

    @staticmethod
    def _draw_hud(img, w, has_bad, metrics, summary):
        color = (38, 38, 220) if has_bad else (74, 163, 22)
        cv2.rectangle(img, (20, 12), (w - 20, 80), (42, 23, 15), -1)
        cv2.rectangle(img, (20, 12), (30, 80), color, -1)
        cv2.rectangle(img, (20, 12), (w - 20, 80), (85, 65, 51), 1, cv2.LINE_AA)
        title = "TU THE SAI!" if has_bad else "TU THE CHUAN"
        if not metrics.get("calibrated"):
            title += " (dang hieu chuan)"
        cv2.putText(img, title, (42, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2, cv2.LINE_AA)
        cv2.putText(img, f"Score: {metrics['posture_score']}%", (w - 185, 48),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 2, cv2.LINE_AA)
        info = (f"Neck:{metrics['neck_angle_deg']}  Trunk:{metrics['trunk_lean_deg']}  "
                f"Hip:{metrics['hip_tilt_deg']}  El.L:{metrics['elbow_angle_l_deg']}  "
                f"El.R:{metrics['elbow_angle_r_deg']}")
        cv2.putText(img, info, (42, 74), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (184, 163, 148), 1, cv2.LINE_AA)
